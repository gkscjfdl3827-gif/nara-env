import unittest
from unittest.mock import Mock, patch
import requests
from core.opening import read_g2b, check_result, OpeningRequestError


def response(status):
    result=Mock(status_code=status)
    if status >= 400:
        result.raise_for_status.side_effect=requests.HTTPError(response=result)
    return result


class OpeningTransportTests(unittest.TestCase):
    def test_home_500_recovers_without_abandoning_bid(self):
        session=Mock(); good=response(200)
        session.get.side_effect=[response(500),good]
        with patch('core.opening.time.sleep'):
            self.assertIs(read_g2b(session,'get','https://www.g2b.go.kr/',timeout=4),good)
        self.assertEqual(session.get.call_count,2)

    def test_read_only_post_retries_server_errors(self):
        session=Mock();good=response(200)
        session.post.side_effect=[response(503),response(502),good]
        with patch('core.opening.time.sleep'):
            self.assertIs(read_g2b(session,'post','https://www.g2b.go.kr/public.do',json={}),good)
        self.assertEqual(session.post.call_count,3)

    def test_timeout_retries_but_forbidden_does_not(self):
        session=Mock();session.get.side_effect=[requests.Timeout(),response(200)]
        with patch('core.opening.time.sleep'):
            read_g2b(session,'get','https://www.g2b.go.kr/')
        session.get.side_effect=[response(403)]
        session.get.reset_mock()
        with self.assertRaises(OpeningRequestError):
            read_g2b(session,'get','https://www.g2b.go.kr/')
        self.assertEqual(session.get.call_count,1)

    def test_exhaustion_is_bounded_and_diagnostics_are_redacted(self):
        session=Mock();session.get.side_effect=[response(500)]*3
        with patch('core.opening.time.sleep'),self.assertRaises(OpeningRequestError) as caught:
            read_g2b(session,'get','https://www.g2b.go.kr/?secret=private')
        self.assertEqual(session.get.call_count,3)
        self.assertIn('HTTP 500',str(caught.exception))
        self.assertNotIn('private',str(caught.exception))
        self.assertNotIn('secret',str(caught.exception))

    def test_bootstrapped_worker_never_reloads_home(self):
        session=Mock();session.headers={};session.cookies=requests.cookies.RequestsCookieJar()
        session.post.return_value=response(200)
        session.post.return_value.json.return_value={'ErrorCode':0,'result':{'onbsRsltClsfList':[]}}
        context=Mock(__enter__=Mock(return_value=session),__exit__=Mock(return_value=False))
        cookies=requests.cookies.RequestsCookieJar();cookies.set('session','seed')
        with patch('core.opening.requests.Session',return_value=context):
            self.assertIsNone(check_result({'bid_no':'R26BK01849794','bid_seq':'000'},cookies=cookies))
        session.get.assert_not_called()
        self.assertEqual(session.cookies.get('session'),'seed')

    def test_preflight_failure_stops_before_any_db_or_notification(self):
        from scripts.check_g2b_connection import check_connection
        session=Mock();session.headers={}
        session.get.side_effect=requests.ConnectTimeout()
        context=Mock(__enter__=Mock(return_value=session),__exit__=Mock(return_value=False))
        with patch('scripts.check_g2b_connection.requests.Session',return_value=context), \
             patch('core.opening.time.sleep'),self.assertRaises(OpeningRequestError):
            check_connection()
        self.assertEqual(session.get.call_count,3)
        session.post.assert_not_called()
        self.assertEqual(session.get.call_args.kwargs['timeout'],(2,3))


if __name__=='__main__':unittest.main()
