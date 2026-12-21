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
    "pending": ["我有什麼東西還沒交", "我還欠哪些作業", "我有哪些功課還沒有交", "什麼作業尚未繳交", "我還有什麼作業要趕", "我還有哪些功課要繳"],
    "courses": ["我的課程清單", "我修了哪幾門課", "這學期選了哪些課程"],
    "plan": ["今天我有什麼要忙", "幫我安排明天的讀書計畫", "今天怎麼安排時間", "今天該先做什麼"],
    "availability": ["今天有多少空閒時間", "我明天有哪些空檔", "今天有幾分鐘可以讀書"],
    "workload": ["這週工作量排得完嗎", "這禮拜能消化多少工作量", "今天時間夠不夠用", "本週的待辦做得完嗎"],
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


# Restrict scope independently of similarity. Reject names, extra clauses, edits and dates.
WORDS = re.compile(
    r"(?:自己|想知道|我|的|有|還|能|可|以|要|需|該|應|幫|請|問|看|查|一下|多少|什麼|哪些|哪幾|幾|門|份|個|事|事情|"
    r"了|呢|嗎|啊|一共|目前|現在|列出|告訴|這學期|本學期|選|修|課程|課|功課|作業|欠|尚未|未繳|還沒|沒有|"
    r"東西|最近|交|繳|趕|今天|今日|明天|明日|這週|本週|這禮拜|本禮拜|時間|空檔|空閒|可用|時段|分鐘|小時|"
    r"讀書|念書|安排|規劃|計畫|計劃|排程|排|忙|做|先|怎麼|工作量|負擔|待辦|消化|得|完|夠不夠|用|來得及)+")
PERIOD = re.compile(r"今天|今日|明天|明日|這週|本週|這禮拜|本禮拜")


def classify(text):
    if len(text) > 28 or not WORDS.fullmatch(text):
        return None
    if not re.search(r"什麼|哪些|幾|多少|嗎|怎麼|幫我|請|夠不夠|哪裡|來得及", text):
        return None
    periods = PERIOD.findall(text)
    if len(periods) > 1 or re.search(r"怎麼.*(?:交|繳)|沒交.*怎麼|沒有時間|沒有空|沒有要", text):
        return None
    intents = set()
    if not periods and re.search(r"功課|作業|東西", text) and re.search(r"欠|未繳|尚未|沒(?:有)?[繳交]|要[趕交繳]", text):
        intents.add("pending")
    if not periods and "課" in text and "功課" not in text and re.search(r"修|選|課程", text):
        intents.add("courses")
    if periods and periods[0] in ("今天", "今日", "明天", "明日"):
        if re.search(r"空檔|空閒|可用|時段|多少時間|幾分鐘|幾小時", text):
            intents.add("availability")
        if re.search(r"忙|安排|規劃|計[畫劃]|排程|先做", text):
            intents.add("plan")
    if periods and re.search(r"工作量|負擔|夠不夠|做得完|排得完|來得及", text):
        intents.add("workload")
    if len(intents) != 1 or (periods and re.search("作業|功課|課程|上課", text)):
        return None
    ranked = sorted(scores(text).items(), key=lambda pair: -pair[1])
    if not ranked:
        return None
    label, score = ranked[0]
    margin = score - (ranked[1][1] if len(ranked) > 1 else 0)
    if label not in intents or not (score >= .78 and margin >= .045):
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
