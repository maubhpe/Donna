---
id: extract_clauses
name: Extract clauses
version: 1.0.0
enabled_default: true
requires_egress: false
tools: [extract_clauses, extract_field]
---

# Extract clauses

Extract playbook-issue answers from a matter contract. Returns a value plus a
verified vault pin when the quote is a substring of the source file; otherwise
`not found` / counsel inference. Closed tool. No network.
