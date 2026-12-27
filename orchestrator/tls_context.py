"""TLS context using the existing verified certifi root bundle; never disable TLS validation."""
import ssl,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
def verified_context():
 for env in ('research-venv','comfy-venv','gpt-research-venv','media-venv'):
  candidates=list((ROOT/env/'lib').glob('python*/site-packages/certifi/cacert.pem'))
  if candidates:return ssl.create_default_context(cafile=str(candidates[0]))
 return ssl.create_default_context()
