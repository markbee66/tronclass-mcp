import json
from streamlit.testing.v1 import AppTest
from tronclass.config import ROOT


def test_panel_is_local_and_has_no_access_to_browsing_data():
    folder = ROOT / 'chrome-extension'
    manifest = json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    assert manifest['manifest_version'] == 3
    assert manifest['permissions'] == ['sidePanel']
    assert not {'content_scripts', 'host_permissions', 'externally_connectable',
                'optional_host_permissions','optional_permissions'} & manifest.keys()
    assert "frame-src http://localhost:*" in manifest['content_security_policy']['extension_pages']
    assert (folder/manifest['side_panel']['default_path']).is_file()
    assert 'openPanelOnActionClick: true' in (folder/manifest['background']['service_worker']).read_text()


def test_panel_uses_existing_mcp_without_remote_model(monkeypatch):
    from tronclass import llm
    class Forbidden:
        def complete(self,*args,**kwargs):
            raise AssertionError('unexpected model connection')
    monkeypatch.setattr(llm,'create_model_client',lambda *args,**kwargs: Forbidden())
    app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=30)
    app.query_params['sidepanel']='1'
    app.run()
    assert not app.exception
    assert not app.title
    assert app.selectbox(key='model_provider').value=='cloudflare_workers'
    app.chat_input[0].set_value('幫我找這周要完成的報告').run()
    assert not app.exception
    result=app.session_state['records'][-1]['result']
    assert '心得報告二' in result['answer']
    assert result['metadata']['mcp_called'] and result['metadata']['model_calls']==0
    assert 'planning_state' not in result['metadata']['mcp']['executed_tools']
