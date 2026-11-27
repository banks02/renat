#!/bin/sh
# Relay keepalive test under realistic load: the 14B model generates in this Sprite while the relay is silent.
curl -s http://127.0.0.1:11434/api/generate -d '{"model":"renat-coder-14b-iq3","prompt":"Write a long, detailed explanation of how Python import resolution works, with many examples.","stream":false,"options":{"num_ctx":7168,"num_predict":400}}' -o /tmp/gen.json &
exec python3 -c 'from renat.relay import _Channel; _Channel.start_heartbeat(); exec(open("scripts/relay_smoke.py").read())'
