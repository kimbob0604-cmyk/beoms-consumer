import json,re,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; PUB=ROOT/"public"
HTML=(PUB/"beauty.html").read_text(); CSS=(PUB/"css/beauty-pilot.css").read_text(); JS=(PUB/"js/beauty-pilot.js").read_text()
class BeautyPilot(unittest.TestCase):
 def test_split_assets(self):
  self.assertIn("css/beauty-pilot.css",HTML); self.assertIn("js/beauty-pilot.js",HTML); self.assertNotIn("<style>",HTML)
 def test_rankings(self):
  d=json.loads((PUB/"data/rankings.json").read_text()); self.assertFalse(d["is_fixture"])
  names=[i["product_name"] for s in d["sections"] for c in s["channels"] for i in c["items"]]
  self.assertNotIn("#toothache",names); self.assertNotIn("#yellowteethcheck",names); self.assertGreaterEqual(len(names),100)
 def test_hooks(self):
  for t in ["pointerdown","dblclick","ArrowRight","prefers-reduced-motion","carouselViewport","explodeBtn","themeBtn","data-src","fmtKST"]: self.assertIn(t,JS)
 def test_asset_budget(self):
  total=sum(p.stat().st_size for p in (PUB/"assets/beauty-pilot").iterdir()); self.assertLessEqual(total,800*1024)
 def test_no_middle_dot(self): self.assertNotIn("\u00b7",HTML+JS)
 def test_schedule(self):
  s=json.loads((ROOT/"ranking_schedule.json").read_text()); self.assertTrue(s["channels"]["oliveyoung"]["enabled"]); self.assertEqual(s["channels"]["oliveyoung"]["dependency"],"mac_browser_session")

class BeautyPilotCoexists(unittest.TestCase):
 """시범 영역이 기존 밸류체인 화면을 대체하지 않고 앞단에 붙어 있는지 (2단계 추가, 기존 단언은 그대로)"""
 def test_existing_beauty_page_is_kept(self):
  for t in ["css/theme.css","css/beauty.css","js/beauty.js","js/util.js","js/stage.js","id=\"hero-chart\"","id=\"firms\"","id=\"kpis\"","data-cut=","--field:#","js/lock.js"]: self.assertIn(t,HTML)
  self.assertLess(HTML.index("css/beauty.css"),HTML.index("css/beauty-pilot.css"))
  self.assertEqual(HTML.count('aria-current="page"'),1)
 def test_pilot_sits_in_front_of_existing_stage(self):
  self.assertLess(HTML.index('id="bp"'),HTML.index('<section class="stage">'))
  self.assertLess(HTML.index('id="bp"'),HTML.index('id="hero-chart"'))
 def test_no_duplicate_ids(self):
  ids=re.findall(r'\sid="([^"]+)"',HTML); self.assertEqual(sorted(set(i for i in ids if ids.count(i)>1)),[])
 def test_pilot_css_is_scoped(self):
  body=re.sub(r"/\*.*?\*/","",CSS,flags=re.S)
  for m in re.finditer(r"(?m)(?:^|\})\s*([^{}@]+)\{",body):
   for sel in m.group(1).split(","):
    sel=sel.strip()
    if sel: self.assertTrue(re.match(r'^(\.bp\b|html\[data-theme=dark\] \.bp\b|html:not\(\[data-theme="light"\]\) \.bp\b)',sel),sel)
 def test_pilot_js_is_isolated(self):
  js=JS.strip(); self.assertTrue(js.startswith("(() => {")); self.assertTrue(js.endswith("})();"))
  self.assertNotIn("closest('.stage')",JS)
 def test_pilot_follows_existing_theme_button(self):
  self.assertIn("getElementById('theme')",JS); self.assertIn('id="theme"',HTML); self.assertIn('id="themeBtn"',HTML)
if __name__=="__main__": unittest.main()
