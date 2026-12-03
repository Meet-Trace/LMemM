"""Build-signing regression: never silently replace an installed stable signer with ad hoc."""
import os,pathlib,subprocess,tempfile,unittest
SCRIPT=pathlib.Path(__file__).resolve().parents[1]/'scripts/sign_app.sh'
class BuildSigningTests(unittest.TestCase):
 def invoke(self,identities='',extra=None):
  with tempfile.TemporaryDirectory() as tmp:
   root=pathlib.Path(tmp);log=root/'signed-identity';app=root/'Trace with spaces.app';app.mkdir()
   security=root/'security';security.write_text('#!/bin/sh\nprintf "%s\\n" "$TEST_IDENTITIES"\n');security.chmod(0o755)
   codesign=root/'codesign';codesign.write_text('#!/bin/sh\nwhile [ "$#" -gt 0 ]; do if [ "$1" = "--sign" ] || [ "$1" = "-s" ]; then shift; printf "%s" "$1" > "$TEST_LOG"; fi; shift; done\n');codesign.chmod(0o755)
   env={k:v for k,v in os.environ.items() if k not in ('TRACE_SIGN_IDENTITY','LMEMM_SIGN_IDENTITY','TRACE_ALLOW_ADHOC')}
   env.update(PATH=str(root)+':/usr/bin:/bin',TEST_LOG=str(log),TEST_IDENTITIES=identities)
   env.update(extra or {})
   p=subprocess.run(['/bin/bash',str(SCRIPT),str(app)],env=env,capture_output=True,text=True)
   return p,log.read_text() if log.exists() else None
 def test_reuses_persistent_local_identity(self):
  p,signed=self.invoke('  1) 1111111111111111111111111111111111111111 "Trace Local Development"\n     1 valid identities found')
  self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(signed,'1111111111111111111111111111111111111111')
 def test_missing_identity_stops_instead_of_changing_permissions(self):
  p,signed=self.invoke('     0 valid identities found')
  self.assertNotEqual(p.returncode,0);self.assertIsNone(signed);self.assertIn('TRACE_SIGN_IDENTITY',p.stderr)
 def test_explicit_identity_has_precedence(self):
  p,signed=self.invoke(extra={'TRACE_SIGN_IDENTITY':'Developer ID Application: Test Person (TEST123)'})
  self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(signed,'Developer ID Application: Test Person (TEST123)')
 def test_legacy_identity_is_supported(self):
  p,signed=self.invoke(extra={'LMEMM_SIGN_IDENTITY':'legacy-signer'})
  self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(signed,'legacy-signer')
 def test_explicit_adhoc_remains_available_for_disposable_tests(self):
  p,signed=self.invoke(extra={'TRACE_SIGN_IDENTITY':'-'})
  self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(signed,'-')
if __name__=='__main__':unittest.main()
