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
        xml=b'<rss><channel><item><title>Climate news - Paper</title><source>Paper</source><link>https://example.com/a</link><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'
        with patch.object(e,"get") as get:
            get.return_value.content=xml
            now=dt.datetime(2026,12,15,9,tzinfo=e.KST)
            result=e.news("test","test",now-dt.timedelta(days=2),now)
            self.assertEqual(result[0]["title"],"Climate news")
            self.assertEqual(e.news("test","test",now-dt.timedelta(hours=1),now),[])
    def test_render_links(self):
        item=dict(title="test",category="news",source="source",date="2026-12-15",detail="detail",url="https://example.com")
        self.assertIn("[기사/원문](https://example.com)",e.render([item],[],False))
if __name__=="__main__":
    unittest.main()
