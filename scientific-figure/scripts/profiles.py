"""Single registry. Journal overrides take precedence over publisher defaults."""
import json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = json.loads((ROOT/'journals'/'profiles.json').read_text(encoding='utf8'))

def key(name):
    return re.sub(r"[\s:_.\-：]", "", name.casefold())

def profile(name):
    for code, info in DB["journals"].items():
        if key(name) in map(key,[code,info["name"],*info.get('aliases',[])]):
            return dict(DB['defaults'], **{**DB['publishers'][info['publisher']],**info,
                                          "code":code,"checked":DB['checked']})
    raise ValueError(f"Unknown journal {name!r}. Choose {', '.join(DB['journals'])}.")

def select(names):
    return [profile(n) for n in (DB["journals"] if names==["all"] else names)]

def save_data(file,data):
    file.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
