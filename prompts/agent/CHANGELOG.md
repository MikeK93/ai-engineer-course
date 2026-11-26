# Prompt changelog

Descriptions and system prompts for the agent. Later versions are compared on the same tasks. This file records what each version was for.

## System prompts (`prompts/agent/vN/system.txt`)

- v1: one line telling the model to use the tools when needed. Deliberately weak baseline.

## Tool descriptions (`prompts/agent/tools-vN.json`)

- v1: one-line descriptions for `search_corpus`, `calculate`, `property_metrics`, `request_more_details`, and `submit_offer`. Parameter texts repeat the parameter name. Deliberately weak baseline.
- v1: `request_more_details` asks for more details, and `submit_offer` records an offer. Still weak.
