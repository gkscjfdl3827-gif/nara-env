import datetime as dt
import unittest
from unittest.mock import patch
import env_news as e

class NewsTest(unittest.TestCase):
    def test_tracking_links(self):
        self.assertEqual(e.canonical("https://example.com/news?id=2&utm_source=x"),"https://example.com/news?id=2")
        self.assertEqual(e.canonical("javascript:alert(1)"),"")
    def test_dedup_and_law_separation(self):
        a=dict(key="a",title="환경영향평가법 개정 관련 주요 뉴스",category="법령·제도",score=2,date="2026-12-15")
        b=dict(a,key="b")
        c=dict(a,key="law:1",category="공포 법령",score=5)
        self.assertEqual(len(e.choose([a,b,c],{})),2)
        self.assertEqual(e.choose([a,b],{"a":a}),[])
    def test_rss_date_and_source(self):
        xml='<rss><channel><item><title>환경영향평가 제도 개정 - Paper</title><source>Paper</source><link>https://example.com/a</link><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'.encode('utf-8')
        with patch.object(e,"get") as get:
            get.return_value.content=xml
            now=dt.datetime(2026,12,15,9,tzinfo=e.KST)
            result=e.news("test","test",now-dt.timedelta(days=2),now)
            self.assertEqual(result[0]["title"],"환경영향평가 제도 개정")
            self.assertEqual(e.news("test","test",now-dt.timedelta(hours=1),now),[])
    def test_render_links(self):
        item=dict(title="test",category="news",source="source",date="2026-12-15",detail="detail",url="https://example.com")
        self.assertIn("[기사/원문](https://example.com)",e.render([item],[],False))
    def test_relevance_policy(self):
        include = {
            "환경영향평가법 시행령 개정안 입법예고": "입법예고 보도",
            "환경영향평가법 개정안 발의": "법안·개정안 보도",
            "환경영향평가법 일부개정 공포": "공포 보도",
            "환경영향평가법 개정 시행 예정": "시행 예정·관련 보도",
            "기후변화영향평가 작성지침 개정": "기후변화영향평가",
            "환경영향평가 부실 법원 판결": "판례·감사·협의 쟁점",
            "대기오염 공정시험기준 개정": "실무 환경기준·측정 변경",
            "토양환경보전법 개정": "법령 변경 보도",
            "환경영향평가법 등 3개 환경법안 국회 통과": "법안 국회 통과 보도",
            "재해 대응 사업 환경영향평가, 신속해진다": "평가 제도·실무",
            "해상풍력 환경영향평가 첫 부동의": "판례·감사·협의 쟁점",
            "사후환경영향조사 협의내용 미이행 적발": "판례·감사·협의 쟁점",
        }
        for title, expected in include.items():
            with self.subTest(title=title):
                self.assertEqual(e.classify(title,"test")[0],expected)
        for title in ["오늘 미세먼지 나쁨", "세계 기후위기 대응 촉구", "철도 환경영향평가 주민설명회 개최",
                      "하천 정비사업 환경영향평가 초안 공람", "환경영향평가 용역 수주",
                      "멸종위기 야생생물 발견", "탄소흡수량 늘어난 도시숲", "소음 민원 증가",
                      "신도시 환경영향평가 착수", "하천 정비사업 환경영향평가 변경 협의", "환경영향평가 시행 사업 착공", "환경영향평가업체 선정 입찰공고", "용인 반도체 방류수 수질기준 대폭 강화", "악취 기준 일률 강화 땐 고용 불안"]:
            with self.subTest(title=title):
                self.assertIsNone(e.classify(title,"test"))
    def test_stage_dedup(self):
        a=dict(key="a",title="환경영향평가법 시행령 일부개정안 입법예고",category="입법예고 보도",score=6,date="2026-12-15")
        b=dict(a,key="b",title="환경영향평가법 시행령 일부개정안 공포",category="공포 보도")
        self.assertEqual(len(e.choose([b],{"a":a})),1)
        self.assertEqual(e.choose([dict(a,key="c")],{"a":a}),[])
    def test_ntfy_empty_briefing(self):
        with patch.dict(e.os.environ,{"ENV_NEWS_NTFY_TOPIC":"test-topic"}), patch.object(e.requests,"post") as post:
            e.notify([],[],False)
            payload=post.call_args.kwargs["json"]
            self.assertIn("신규 주요 소식 없음",payload["message"])
            self.assertEqual(payload["topic"],"test-topic")
            post.return_value.raise_for_status.assert_called_once()
    def test_empty_briefing(self):
        self.assertIn("신규 주요 소식 없음",e.render([],[],False))
        self.assertIn("성공한 수집원 기준",e.render([],["test"],False))
if __name__=="__main__":
    unittest.main()
