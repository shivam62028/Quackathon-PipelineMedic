import unittest
import httpx

class UrlTests(unittest.TestCase):
    def test_url(self):
        self.assertEqual(httpx.URL("https://example.com").host, "example.com")
