import json
import unittest
from unittest.mock import patch

from knitpick import gateway


class GatewayTest(unittest.TestCase):
    def setUp(self):
        gateway._prefix.cache_clear()
        self.addCleanup(gateway._prefix.cache_clear)

    @patch("knitpick.gateway.subprocess.check_output")
    def test_refuse_wrong_host_or_restricted_policy(self, discover):
        for match, host in [("connected", "example.org"), ("restricted", "sprite.internal")]:
            discover.return_value = json.dumps(
                {
                    "match": match,
                    "connector": {"gateway_base_url": f"http://{host}/v1/gateway/pinecone/x"},
                }
            )
            with self.assertRaises(gateway.ConnectorError):
                gateway.query([1], {}, 1)

    @patch("knitpick.gateway.request")
    def test_untrusted_ids(self, request):
        for matches in [None, [], [{"id": "a"}] * 2, [{}, {}], [{"id": []}] * 2]:
            request.return_value = {"matches": matches}
            with self.assertRaises(gateway.ConnectorError):
                gateway.query([1], {}, 2)

    @patch("knitpick.gateway._prefix", return_value="/v1/gateway/pinecone/test")
    @patch("knitpick.gateway.HTTPConnection")
    @patch("knitpick.gateway.time.sleep")
    def test_single_retry_and_no_redirects(self, sleep, connection, prefix):
        response = connection.return_value.getresponse.return_value
        response.status = 429
        with self.assertRaises(gateway.ConnectorError):
            gateway.query([1], {}, 1)
        self.assertEqual(connection.call_count, 2)
        response.status = 302
        with self.assertRaises(gateway.ConnectorError):
            gateway.query([1], {}, 1)
        self.assertEqual(connection.call_count, 3)
        response.status = 200
        response.read.return_value = b'{"matches":[{"id":"a"}]}'
        self.assertEqual(gateway.query([1], {"motif": "tree"}, 1), ["a"])

    @patch("knitpick.gateway._prefix", return_value="/v1/gateway/pinecone/test")
    @patch("knitpick.gateway.HTTPConnection")
    @patch("knitpick.gateway.time.sleep")
    def test_query_timeout_allows_one_longer_retry(self, sleep, connection, prefix):
        client = connection.return_value
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"matches":[{"id":"a"}]}'
        client.getresponse.side_effect = [TimeoutError(), response]
        self.assertEqual(gateway.query([1], {}, 1), ["a"])
        self.assertEqual([c.kwargs["timeout"] for c in connection.call_args_list], [4, 9])
        self.assertEqual(client.close.call_count, 2)
        sleep.assert_called_once_with(0.25)
