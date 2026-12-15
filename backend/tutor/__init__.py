# SPDX-License-Identifier: AGPL-3.0-only
"""Optional "Ask" tutor: answers a student's question from the simulation they are looking at.

The tutor is domain-neutral. Each lab sends a short list of facts about its current
scene (components, solved values, what the student selected); the tutor turns them into
a prompt and streams the answer from a local Ollama model or an OpenAI-compatible API.
Nothing here is needed for the labs to work: when no model is reachable the panel hides.
"""
