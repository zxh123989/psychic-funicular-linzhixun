#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""林智助手本地服务。仅依赖Python标准库。"""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
from pathlib import Path
import json, os, re, urllib.request, urllib.error, mimetypes, time, uuid

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
KB_PATH = ROOT / "data" / "knowledge_base.json"
KB = json.loads(KB_PATH.read_text(encoding="utf-8"))
APP_NAME = "林智巡"
DISCLAIMER = "本系统仅提供学习和初步观察线索，不构成病虫害确诊或防治处方。重要情况请联系当地林业技术人员现场核查。"
SESSIONS = {}

def tokenize(text):
    # Character bigrams are a lightweight fallback for Chinese text search.
    s = re.sub(r"\s+", "", str(text).lower())
    words = set(re.findall(r"[a-z0-9_]+", s))
    words.update(s[i:i+2] for i in range(max(0, len(s)-1)))
    words.update(s)
    return words

def retrieve(query, limit=4):
    q = tokenize(query)
    scored = []
    for item in KB:
        corpus = " ".join([item["title"], item["category"], item["content"], " ".join(item["keywords"])])
        c = tokenize(corpus)
        score = len(q & c)
        # exact keyword/title boosts
        for kw in item["keywords"]:
            if kw.lower() in query.lower():
                score += 5
        if item["title"] in query:
            score += 8
        if score:
            scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [x[1] for x in scored[:limit]]

def local_answer(question):
    hits = retrieve(question)
    q = question.strip()
    if not q:
        return {"answer":"请先输入一个林学相关问题。", "sources":[], "mode":"本地知识库模式"}
    if any(k in q for k in ["叶片","发黄","黄叶","斑点","枯萎","虫","病害","异常","树叶"]):
        answer = ("建议先把现象作为“待核查线索”，不要仅凭单张照片或单一症状直接判断病名。"
                  "\n\n可以按以下顺序补充观察：\n1. 树种或疑似树种、所在地区及生境；\n2. 症状出现在新叶、老叶、枝梢还是整株；\n3. 叶片斑点的颜色、形状、边缘和分布；\n4. 是否发现虫体、虫粪、菌丝或蛀孔；\n5. 近期降雨、干旱、积水、施肥或药剂使用情况；\n6. 同一地点受影响植株的比例和变化趋势。\n\n不同病原、生理胁迫和环境因素可能产生相似症状。建议拍摄整株、枝条和叶片正反面照片，并由林业技术人员现场核查。")
    elif any(k in q for k in ["树种","是什么树","识别植物"]):
        answer = ("树种识别应综合多个形态特征，不建议只凭一片叶子下结论。请记录：叶序（互生/对生/轮生）、单叶或复叶、叶形与叶缘、叶脉、叶柄、芽、树皮、花果和整体树形；同时记录季节与生境。若你补充这些信息，我可以帮你缩小检索范围。")
    elif any(k in q for k in ["遥感","无人机","卫星"]):
        answer = ("遥感和无人机可从不同尺度获取森林影像，用于林地变化、林冠状况和异常区域筛查。分析时要考虑影像分辨率、获取时间、云雾、地形阴影、传感器差异和分类误差。遥感适合发现线索与跟踪变化，重要结论应结合地面样地或现场调查验证。")
    elif any(k in q for k in ["间伐","经营","抚育","更新"]):
        answer = ("森林经营措施需要结合经营目标、树种组成、林龄、林分密度、立地条件和生态功能确定。间伐、抚育、补植更新或封育保护都不能脱离现场调查数据直接套用。建议先明确林分现状与经营目标，再查阅当地森林经营方案和技术规程。")
    elif hits:
        lead = hits[0]
        answer = f"根据本地林学知识库，与你的问题较相关的内容是：\n\n**{lead['title']}**\n{lead['content']}\n\n"
        if len(hits) > 1:
            answer += "还可以参考：" + "；".join(x["title"] for x in hits[1:])
        answer += "\n\n如果你补充具体树种、地区、观测条件或课程背景，我可以进一步整理。"
    else:
        answer = ("本地知识库暂时没有检索到足够匹配的条目。你可以尝试把问题具体化，例如说明树种、林分类型、观测指标或希望解决的林学任务。"
                  "\n\n当前为本地知识库模式，不会编造未检索到的专业结论。")
    return {"answer":answer, "sources":[{"id":x["id"],"title":x["title"],"category":x["category"],"source":x["source"]} for x in hits], "mode":"本地知识库与规则辅助模式"}

def llm_answer(question, history=None):
    base = os.getenv("LINZHI_API_BASE","").strip()
    key = os.getenv("LINZHI_API_KEY","").strip()
    model = os.getenv("LINZHI_MODEL","gpt-4o-mini").strip()
    if not (base and key):
        return None
    hits = retrieve(question, 5)
    context = "\n\n".join(f"[{x['title']}] {x['content']} 来源：{x['source']}" for x in hits)
    system = ("你是林智助手，一名谨慎的林学学习辅助助手。使用中文回答，优先依据提供的知识库内容。"
              "区分事实、推测与建议；不得仅凭叶片症状确诊病害，不得编造药剂剂量或防治处方。"
              "若证据不足，明确说明并建议现场核查。回答末尾提示重要结论需核验。\n\n知识库：\n"+context)
    messages = [{"role":"system","content":system}]
    if isinstance(history,list):
        for m in history[-6:]:
            if isinstance(m,dict) and m.get("role") in ("user","assistant") and isinstance(m.get("content"),str):
                messages.append({"role":m["role"],"content":m["content"][:3000]})
    messages.append({"role":"user","content":question[:5000]})
    url = base.rstrip("/") + "/chat/completions"
    payload = json.dumps({"model":model,"messages":messages,"temperature":0.25}).encode("utf-8")
    req = urllib.request.Request(url,data=payload,headers={"Content-Type":"application/json","Authorization":"Bearer "+key},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=35) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        answer = data["choices"][0]["message"]["content"]
        return {"answer":answer,"sources":[{"id":x["id"],"title":x["title"],"category":x["category"],"source":x["source"]} for x in hits],"mode":"已连接大模型 + 林学知识库"}
    except Exception as e:
        return {"answer":"大模型接口暂时不可用，已自动切换到本地知识库模式。\n\n"+local_answer(question)["answer"]+"\n\n接口提示："+str(e)[:180],
                "sources":[{"id":x["id"],"title":x["title"],"category":x["category"],"source":x["source"]} for x in hits],"mode":"本地备用模式"}

def analyze_symptoms(data):
    fields = {k:str(data.get(k,"")).strip() for k in ["tree","region","symptom","part","distribution","environment","duration"]}
    if not fields["symptom"]:
        return {"error":"请至少填写症状描述。"}
    text = " ".join(fields.values()).lower()
    possibilities = []
    if any(x in text for x in ["黄","褪绿","发白"]):
        possibilities += ["水分胁迫或根系吸收异常","养分供应失衡","病原或虫害造成的叶片损伤"]
    if any(x in text for x in ["斑","点","坏死","褐"]):
        possibilities += ["真菌或细菌性病害等生物因素","日灼、药害或机械损伤等非生物因素"]
    if any(x in text for x in ["卷","皱","畸形","缺刻","孔"]):
        possibilities += ["昆虫取食或刺吸危害","环境胁迫或药剂影响"]
    if any(x in text for x in ["萎","枯","落叶","枝梢"]):
        possibilities += ["水分供应异常或根系受损","枝干病害、根部问题或其他生理胁迫"]
    if not possibilities:
        possibilities = ["需结合树种、生境和更多症状特征进一步观察"]
    possibilities = list(dict.fromkeys(possibilities))
    return {
      "summary":"已根据填写信息整理出需要进一步核查的方向。以下为观察线索，不是病害诊断。",
      "fields":fields,
      "possibilities":possibilities[:5],
      "next_steps":["拍摄整株、受害枝条、叶片正面和背面，保持照片清晰并记录日期。","观察同一林分中受影响植株的比例，以及症状是否从局部向周围扩展。","检查土壤干湿、排水、近期天气、施肥和药剂使用记录。","留意是否存在虫体、虫粪、蛀孔、菌丝或病斑边缘特征。","涉及大面积枯死、快速扩展或重要林木时，联系当地林业技术人员现场核查。"],
      "disclaimer":DISCLAIMER
    }

class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, content_type="application/json; charset=utf-8"):
        if isinstance(body,str): body=body.encode("utf-8")
        self.send_response(code); self.send_header("Content-Type",content_type); self.send_header("Content-Length",str(len(body))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(body)
    def _json(self):
        n=int(self.headers.get("Content-Length","0"))
        if n>1000000: raise ValueError("请求内容过大")
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}")
    def do_GET(self):
        path=urlparse(self.path).path
        if path=="/api/health":
            configured=bool(os.getenv("LINZHI_API_BASE") and os.getenv("LINZHI_API_KEY"))
            return self._send(200,json.dumps({"ok":True,"app":APP_NAME,"version":"1.0.0","llm_configured":configured,"kb_count":len(KB)},ensure_ascii=False))
        if path=="/api/knowledge":
            return self._send(200,json.dumps(KB,ensure_ascii=False))
        if path=="/":
            path="/index.html"
        file=(STATIC/path.lstrip("/")).resolve()
        if STATIC.resolve() not in file.parents and file!=STATIC.resolve(): return self._send(403,"Forbidden","text/plain")
        if file.exists() and file.is_file():
            ctype=mimetypes.guess_type(str(file))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript","application/json"): ctype += "; charset=utf-8"
            return self._send(200,file.read_bytes(),ctype)
        return self._send(404,"Not found","text/plain; charset=utf-8")
    def do_POST(self):
        try: data=self._json()
        except Exception as e: return self._send(400,json.dumps({"error":str(e)},ensure_ascii=False))
        path=urlparse(self.path).path
        if path=="/api/chat":
            q=str(data.get("question","")).strip()
            if len(q)>5000: return self._send(400,json.dumps({"error":"问题过长，请控制在5000字以内。"},ensure_ascii=False))
            result=llm_answer(q,data.get("history")) or local_answer(q)
            return self._send(200,json.dumps(result,ensure_ascii=False))
        if path=="/api/analyze":
            return self._send(200,json.dumps(analyze_symptoms(data),ensure_ascii=False))
        if path=="/api/search":
            q=str(data.get("q",""))
            hits=retrieve(q,8)
            return self._send(200,json.dumps({"items":hits},ensure_ascii=False))
        if path=="/api/report":
            result=analyze_symptoms(data)
            if "error" in result: return self._send(400,json.dumps(result,ensure_ascii=False))
            report={"title":"林木健康初步观察记录","created_at":time.strftime("%Y-%m-%d %H:%M"),"observations":result["fields"],"possible_directions":result["possibilities"],"recommended_followup":result["next_steps"],"disclaimer":DISCLAIMER}
            return self._send(200,json.dumps(report,ensure_ascii=False))
        return self._send(404,json.dumps({"error":"接口不存在"},ensure_ascii=False))
    def log_message(self, fmt, *args):
        print("[林智助手] "+(fmt%args))

if __name__=="__main__":
    port=int(os.getenv("PORT", os.getenv("LINZHI_PORT","8765")))
    server=ThreadingHTTPServer(("0.0.0.0",port),Handler)
    print(f"\n{APP_NAME} 已启动，监听端口：{port}")
    print("按 Ctrl+C 停止服务。")
    server.serve_forever()
