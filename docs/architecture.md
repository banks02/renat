# Architecture
See README "Architecture and trust boundaries". Modules: controller (state machine + verdicts), agent_rpc
(runs inside the agent Sprite), sprite_adapter (repair worker), policy/repair/analysis (planning), profiles/verify
(checks), state/evidence/report (records), ui (dashboard).
