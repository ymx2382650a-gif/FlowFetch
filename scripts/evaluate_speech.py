"""Score the original local two-voice fixture, never external recordings."""
from pathlib import Path
import sys,re,json
from opencc import OpenCC
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from flowfetch.media import subtitle_rows
from examples import dialogue
cc=OpenCC('t2s')

def distance(a,b):
    prev=list(range(len(b)+1))
    for i,ch in enumerate(a,1):
        row=[i]
        for j,c in enumerate(b,1):row.append(min(row[-1]+1,prev[j]+1,prev[j-1]+(ch!=c)))
        prev=row
    return prev[-1]

def test(path):
    entries=subtitle_rows(path)
    visible=[e['text'].split('：',1)[-1] for e in entries]
    refs=' '.join(t for a,b,s,t in dialogue)
    heard=cc.convert(' '.join(visible))
    labels=[e['text'].split('：',1)[0] for e in entries]
    scores={}
    for name,pattern in [('zh',r'[\u3400-\u9fff]'),('en',r"[a-z]+")]:
        truth=re.findall(pattern,refs.casefold())
        actual=re.findall(pattern,heard.casefold())
        errors=distance(truth,actual)
        scores[name]=dict(total=len(truth),errors=errors,error_rate_pct=round(100*errors/len(truth),2))
    return dict(scores=scores,cues=len(entries),speakers=labels,timestamps_ok=all(0<=row['start']<row['end']<=23.67 for row in entries),text=visible)
if __name__=='__main__':
    folder=Path(sys.argv[1])/'验证导出'
    r={model:test(folder/file) for model,file in [('sense','双人测试_文案.srt'),('whisper','voice_文案.srt')]}
    print(json.dumps(r,indent=2,ensure_ascii=False))
    (folder.parent/'score.json').write_text(json.dumps(r,indent=2,ensure_ascii=False),'utf-8')
