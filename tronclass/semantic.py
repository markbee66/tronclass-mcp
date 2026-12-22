"""Local BGE intent suggestions. Only bounded, read-only requests qualify."""
from functools import lru_cache
from hashlib import sha256
import re

from tronclass.config import ROOT

BASE = ROOT / "app_data" / "bge-small-zh-v1.5"
REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781"
FILES = {
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    "onnx/model_quantized.onnx": "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
}
EXAMPLES = {
    "pending": ["哪些功課還沒做完", "我有什麼東西還沒交", "我還欠哪些作業", "我有哪些功課還沒有交", "什麼作業尚未繳交", "我還有什麼作業要趕", "我還有哪些功課要繳"],
    "courses": ["我選了哪幾個科目", "這學期我上哪些課", "我的課程清單", "我修了哪幾門課", "這學期選了哪些課程"],
    "plan": ["我今天要處理什麼事", "今天我有什麼要忙", "幫我安排明天的讀書計畫", "今天怎麼安排時間", "今天該先做什麼"],
    "availability": ["我今天幾點有空", "明天有空嗎", "今天能念多久", "今天可以讀多久", "今天有多少空閒時間", "我明天有哪些空檔", "今天有幾分鐘可以讀書"],
    "workload": ["這週忙得完嗎", "這禮拜來得及嗎", "這星期時間夠用嗎", "這週工作量排得完嗎", "這禮拜能消化多少工作量", "今天時間夠不夠用", "本週的待辦做得完嗎"],
    "other": ["我交了哪些作業", "今天有什麼課", "我已經做了什麼", "看之前排的計畫", "我如何繳交作業"],
}


def available():
    return all((BASE / name.split("/")[-1]).is_file() for name in FILES)


@lru_cache(maxsize=1)
def encoder():
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    def verified(name):
        data = (BASE / name.split("/")[-1]).read_bytes()
        if sha256(data).hexdigest() != FILES[name]:
            raise ValueError("Invalid local embedding file")
        return data

    tok = Tokenizer.from_str(verified("tokenizer.json").decode())
    tok.enable_padding()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(verified("onnx/model_quantized.onnx"), options,
                                   providers=["CPUExecutionProvider"])

    def embed(texts):
        batch = tok.encode_batch(texts)
        fields = {"input_ids": "ids", "attention_mask": "attention_mask", "token_type_ids": "type_ids"}
        inputs = {i.name: np.asarray([getattr(b, fields[i.name]) for b in batch], dtype=np.int64)
                  for i in session.get_inputs()}
        vectors = session.run(None, inputs)[0][:, 0, :]
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    labels = [label for label, texts in EXAMPLES.items() for _ in texts]
    return embed, labels, embed([x for texts in EXAMPLES.values() for x in texts])


def scores(text):
    if not available():
        return {}
    try:
        embed, labels, vectors = encoder()
        values = vectors @ embed([text])[0]
        return {label: max(float(v) for v, key in zip(values, labels) if key == label)
                for label in EXAMPLES}
    except Exception:
        # Optional runtime, incompatible CPU, or missing/corrupt files: never guess.
        return {}


# Exclude unsupported scopes and operations, without requiring every word
# to appear in a hand-maintained vocabulary.
EXCLUDED = re.compile(
    r'已經|已繳|已交|昨天|前天|下週|上週|上次|剛才|取消|新增|保存|修改|刪除|移除|更新|標記|寫入|'
    r'存檔|儲存|順便|另外|以及|和待辦|或是|比較|衝突|補交|逾期|遲交|怎麼交|如何交|'
    r'學(?:功課|作業)|(?:能|可以)做(?!什麼)|那門|這門|那個|這個|上一個|下一個|考試|成績|學分|'
    r'不要|不想|不是|沒有要|上課|停課|作業[一二三四五六七八九十]|[0-9,，。;；:：]')
PERIOD = re.compile(r"今天|今日|明天|明日|這週|本週|這禮拜|本禮拜")


@lru_cache(maxsize=1)
def work_prototypes():
    embed, _, _ = encoder()
    examples = {
        'completion': ('我需要完成哪些作業','我有什麼報告要趕完','哪些功課得做完','我要忙哪些報告'),
        'submission': ('有哪些報告要繳交','什麼功課得交出去','哪些作業截止','有哪些報告要上交'),
        'other': ('我有哪些報告做完了','哪些作業已繳交','如何寫報告','幫我完成作業'),
    }
    return {kind:embed(list(samples)) for kind,samples in examples.items()}


def classify_scoped_work(text):
    """Keep scope out of embeddings. Only choose between bounded read operations."""
    if not available() or len(text)>60 or EXCLUDED.search(text):
        return None
    objects = re.findall(r'心得報告|報告|作業|功課', text)
    if len(objects)!=1 or not re.search(r'哪些|什麼|哪幾份',text):
        return None
    # No free text slots for course names, conditions, past tense or mutations.
    rest = text.replace(objects[0],'')
    if not re.fullmatch(r'(?:我|還|有|哪些|什麼|哪幾份|的|得|要|需|該|趕|忙|處理|完成|做|完|交|繳|上|出去|截止|到期|呢)+',rest):
        return None
    completion = bool(re.search(r'趕|忙|處理|完成|做',rest))
    submission = bool(re.search(r'交|繳|到期|截止',rest))
    if completion == submission or not re.search(r'得|要|需|該|截止|到期',rest):
        return None
    try:
        embed, _, _ = encoder()
        vector = embed([text])[0]
        ranked = sorted(((float(max(matrix @ vector)),kind)
                         for kind,matrix in work_prototypes().items()),reverse=True)
    except Exception:
        return None
    (score, label),(second,_) = ranked[:2]
    if label != ('completion' if completion else 'submission') or not (score>=.78 and score-second>=.045):
        return None
    return dict(intent='scoped_due', category=objects[0] if '報告' in objects[0] else '',
                include_tasks=completion, model='bge-small-zh-v1.5', revision=REVISION,
                similarity=round(score,4),margin=round(score-second,4))


def classify(text):
    text = text.replace("星期", "週")
    if len(text) > 80 or EXCLUDED.search(text):
        return None
    if not re.search(r"什麼|哪些|幾|多少|多久|嗎|怎麼|幫我|請|夠不夠|哪裡|來得及|何時|列出|安排|規劃|空檔|忙得完", text):
        return None
    periods = PERIOD.findall(text)
    if len(periods) > 1 or re.search(r"怎麼.*(?:交|繳)|沒交.*怎麼|沒有時間|沒有空|沒有要", text):
        return None
    # Scope and polarity are safety checks. Let the encoder choose the
    # operation instead of requiring a second keyword classifier to predict it.
    if periods and re.search(r"作業|功課|課|科目|要交|要繳", text):
        return None
    if not periods and re.search(r"待辦|排程|計畫|計劃|時段|空檔|工作量", text):
        return None
    if re.search(r"有空做|沒有交.*交了|課程.*作業|作業.*課程|沒有課|排了|做了|上次|剛才", text):
        return None
    ranked = sorted(scores(text).items(), key=lambda pair: -pair[1])
    if not ranked:
        return None
    label, score = ranked[0]
    margin = score - (ranked[1][1] if len(ranked) > 1 else 0)
    if not (score >= .78 and margin >= .045):
        return None
    daily = periods and periods[0] in ("今天", "今日", "明天", "明日")
    if label == "pending":
        if periods or not re.search(r"功課|作業|東西", text) or not re.search(
                r"欠|未繳|尚未|沒(?:有)?[繳交]|沒做完|要[趕交繳]", text):
            return None
    elif label == "courses":
        if periods or not re.search(r"課|科目", text) or re.search(r"功課|作業|欠|交|繳|沒|尚未", text):
            return None
    elif label == "availability":
        if not re.search(r"空|時間|多久|幾點|時段|小時|分鐘", text):
            return None
        if not periods or re.search(r"安排|排程|計畫|計劃|夠不夠|來得及|工作量|待辦", text):
            return None
    elif label == "plan":
        if not re.search(r"要忙|忙什麼|安排|規劃|排程|計畫|計劃|處理|先做|要做|該做", text):
            return None
        if not daily or re.search(r"多久|多少時間|幾分鐘|幾小時|空檔|時段|工作量|夠用", text):
            return None
    elif label == "workload":
        if not re.search(r"時間|工作量|負擔|來得及|得完|待辦|夠用", text):
            return None
        if not periods or re.search(r"排程|計畫|計劃|安排|空檔|時段", text):
            return None
    else:
        return None
    return {"intent": label, "similarity": round(score, 4), "margin": round(margin, 4),
            "model": "bge-small-zh-v1.5", "revision": REVISION}


def install():
    """Install public assets explicitly at setup. No downloads during classification."""
    import tempfile
    from pathlib import Path
    from urllib.request import urlopen

    BASE.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        path = BASE / name.split("/")[-1]
        if path.is_file() and sha256(path.read_bytes()).hexdigest() == expected:
            continue
        url = f"https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/{REVISION}/{name}"
        with urlopen(url, timeout=30) as response:
            data = response.read(25_000_001)
        if sha256(data).hexdigest() != expected:
            raise ValueError("Unexpected embedding file checksum")
        with tempfile.TemporaryDirectory(dir=BASE) as stage:
            temp = Path(stage) / path.name
            temp.write_bytes(data)
            temp.replace(path)


if __name__ == "__main__":
    install()
