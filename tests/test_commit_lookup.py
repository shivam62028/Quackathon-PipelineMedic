import asyncio
import unittest
from unittest.mock import AsyncMock
from github_flow import GitHubFlow

class CommitLookupTests(unittest.TestCase):
 def test_bounded_lookup_supports_produck_envelope(self):
  async def check():
   sha="a"*40;r=type("Router",(),{})();r.call=AsyncMock(return_value={"status":200,"body_truncated":False,"body":{"commits":[{"sha":sha,"commit":{"message":"fix"}}]}})
   f=GitHubFlow(r,lambda x:x,RuntimeError)
   result=await f.commit_summary("o/r",sha)
   self.assertEqual(result["sha"],sha);self.assertNotIn("files",result)
   code=r.call.call_args.args[1]
   self.assertIn('"per_page": 1',code);self.assertIn('"sha": "'+sha+'"',code)
   self.assertNotIn('/commits/{ref}',code)
  asyncio.run(check())
 def test_truncated_lookup_still_refused(self):
  async def check():
   r=type("Router",(),{})();r.call=AsyncMock(return_value={"status":200,"body_truncated":True,"body":{"commits":[{"sha":"a"*40}]}})
   with self.assertRaisesRegex(RuntimeError,"truncated"):await GitHubFlow(r,lambda x:x,RuntimeError).call("commit",{"owner":"o","repo":"r","ref":"HEAD"})
  asyncio.run(check())
 def test_mismatched_commit_is_refused(self):
  async def check():
   r=type("Router",(),{})();r.call=AsyncMock(return_value={"status":200,"body":{"commits":[{"sha":"b"*40}]}})
   with self.assertRaisesRegex(RuntimeError,"does not match"):await GitHubFlow(r,lambda x:x,RuntimeError).call("commit",{"owner":"o","repo":"r","ref":"a"*40})
  asyncio.run(check())
