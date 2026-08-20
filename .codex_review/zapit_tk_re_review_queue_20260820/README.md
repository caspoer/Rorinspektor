# Zapit TK/RE review queue

This queue is read-only. It excludes images with objectively bad boxes and byte-identical duplicates. The existing Zapit class names are only source hints. A row becomes training data only after a final decision and a verified tight YOLO box.

Decision rules:

- One independent side branch: TK.
- Main pipe route visibly changes direction between two mouths: RE.
- Two independent side branches: two TK.
- Unclear structure: EXCLUDE from secure ground truth.
