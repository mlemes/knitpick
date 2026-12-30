import json
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, call, patch

from knitpick import gateway


class RetryTest(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        gateway._prefix.cache_clear()
        self.addCleanup(gateway._prefix.cache_clear)
        self.stack.enter_context(
            patch.object(gateway.time, "monotonic", side_effect=lambda: self.now)
        )
        self.sleep = self.stack.enter_context(
            patch.object(gateway.time, "sleep", side_effect=self.advance)
        )
        # create=True permits the red test to run before gateway imports random.
        self.random = self.stack.enter_context(patch.object(gateway, "random", create=True))
        self.random.uniform.side_effect = [0.10, 0.25]
        self.discover = self.stack.enter_context(patch.object(gateway.subprocess, "check_output"))
        self.discover.return_value = json.dumps(
            {
                "match": "connected",
                "connector": {
                    "gateway_base_url": "http://sprite.internal/v1/gateway/pinecone/test"
                },
            }
        ).encode()
        self.connection = self.stack.enter_context(patch.object(gateway, "HTTPConnection"))

    def advance(self, seconds):
        self.now += seconds

    def clients(self, *outcomes):
        clients = []
        for outcome in outcomes:
            client = Mock()
            if isinstance(outcome, BaseException):
                client.getresponse.side_effect = outcome
            else:
                response = client.getresponse.return_value
                response.status = outcome
                response.read.return_value = b'{"matches":[{"id":"a"}]}'
            clients.append(client)
        self.connection.side_effect = clients
        return clients

    def test_header_timeouts_recover_with_independent_bounded_delays(self):
        clients = self.clients(TimeoutError(), TimeoutError(), 200)
        with gateway.query_deadline(10):
            self.assertEqual(gateway.query([1], {}, 1), ["a"])
        self.assertEqual([c.kwargs["timeout"] for c in self.connection.call_args_list], [3, 3, 3])
        self.assertEqual(self.random.uniform.call_args_list, [call(0.10, 0.25), call(0.10, 0.25)])
        self.assertEqual(self.sleep.call_args_list, [call(0.10), call(0.25)])
        for client in clients:
            client.close.assert_called_once_with()
        clients[-1].getresponse.return_value.close.assert_called_once_with()

    def test_three_failures_never_make_fourth_attempt(self):
        clients = self.clients(TimeoutError(), TimeoutError(), TimeoutError())
        with gateway.query_deadline(10), self.assertRaises(gateway.ConnectorError):
            gateway.query([1], {}, 1)
        self.assertEqual(self.connection.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)
        for client in clients:
            client.close.assert_called_once_with()

    def test_retryable_http_statuses_recover_within_deadline(self):
        clients = self.clients(429, 503, 200)
        with gateway.query_deadline(10):
            self.assertEqual(gateway.query([1], {}, 1), ["a"])
        self.assertEqual(self.connection.call_count, 3)
        self.assertEqual(self.random.uniform.call_args_list, [call(0.10, 0.25), call(0.10, 0.25)])
        self.assertEqual(self.sleep.call_args_list, [call(0.10), call(0.25)])
        for client in clients:
            client.getresponse.return_value.close.assert_called_once_with()
            client.close.assert_called_once_with()

    def test_late_failure_never_sleeps_or_requests_after_expiry(self):
        client = self.clients(TimeoutError())[0]

        def timeout_late():
            self.now = 1
            raise TimeoutError

        client.getresponse.side_effect = timeout_late
        with gateway.query_deadline(1), self.assertRaises(gateway.ConnectorError):
            gateway.query([1], {}, 1)
        self.assertEqual(self.connection.call_count, 1)
        self.sleep.assert_not_called()
        self.random.uniform.assert_not_called()
        client.close.assert_called_once_with()

    def test_permanent_refusals_and_redirects_are_not_retried(self):
        for status in (400, 403, 302):
            with self.subTest(status=status):
                self.connection.reset_mock()
                self.sleep.reset_mock()
                self.random.reset_mock()
                client = self.clients(status)[0]
                with gateway.query_deadline(10), self.assertRaises(gateway.ConnectorError):
                    gateway.query([1], {}, 1)
                self.assertEqual(self.connection.call_count, 1)
                self.sleep.assert_not_called()
                self.random.uniform.assert_not_called()
                client.getresponse.return_value.close.assert_called_once_with()
                client.close.assert_called_once_with()

    def test_insufficient_time_for_delay_does_not_sleep_or_retry(self):
        client = self.clients(TimeoutError())[0]

        def timeout_near_deadline():
            self.now = 0.95
            raise TimeoutError

        client.getresponse.side_effect = timeout_near_deadline
        with gateway.query_deadline(1), self.assertRaises(gateway.ConnectorError):
            gateway.query([1], {}, 1)
        self.assertEqual(self.connection.call_count, 1)
        self.sleep.assert_not_called()
        client.close.assert_called_once_with()

    def test_shared_deadline_includes_discovery_and_clips_later_query(self):
        self.clients(200, 200)

        def discover(*args, **kwargs):
            self.advance(2)
            return json.dumps(
                {
                    "match": "connected",
                    "connector": {
                        "gateway_base_url": "http://sprite.internal/v1/gateway/pinecone/test"
                    },
                }
            ).encode()

        self.discover.side_effect = discover
        with gateway.query_deadline(6):
            self.assertEqual(gateway.query([1], {}, 1), ["a"])
            self.advance(2.5)
            self.assertEqual(gateway.query([1], {}, 1), ["a"])
            self.advance(1.5)
            with self.assertRaises(TimeoutError):
                gateway.query([1], {}, 1)
        self.assertEqual([c.kwargs["timeout"] for c in self.connection.call_args_list], [3, 1.5])
        self.assertEqual(self.discover.call_count, 1)
        self.sleep.assert_not_called()

    def test_admin_inside_deadline_is_attempted_once(self):
        client = self.clients(TimeoutError())[0]
        with gateway.query_deadline(10), self.assertRaises(gateway.ConnectorError):
            gateway.request("/indexes", {"name": "example"})
        self.assertEqual(self.connection.call_count, 1)
        self.assertEqual(self.connection.call_args.kwargs["timeout"], gateway.ADMIN_TIMEOUT)
        self.sleep.assert_not_called()
        self.random.uniform.assert_not_called()
        client.close.assert_called_once_with()

    def test_standalone_query_keeps_fixed_retry_policy(self):
        self.clients(TimeoutError(), 200)
        self.assertEqual(gateway.query([1], {}, 1), ["a"])
        self.assertEqual([c.kwargs["timeout"] for c in self.connection.call_args_list], [4, 9])
        self.sleep.assert_called_once_with(0.25)
        self.random.uniform.assert_not_called()


if __name__ == "__main__":
    unittest.main()
