# Bugfix notes

## Bug 1
desktop/main.cjs:65-78 silently restored the window after a small/invalid rectangle. ui/Workspace.tsx:248-251 navigated only for a successful crop, so errors displayed by the hidden replay component were invisible from Account. Fractional pointer coordinates could fail the integer check. A valid crop opens a matching dialog, not an image inference service. ui/main.tsx:789-868 requires an archive, matching interval and time range because pixels do not provide historical quotes or depth. Local replay had no fetch deadline.

## Bug 2
src/tradewise/server.py:157-163 overwrote every positive historical signal from research.decision with NO TRADE after simulation. That protected live advice but also erased the historical signal the replay was intended to show. Preserve the model output as historical only. The market, cost, position and risk gates still apply.

## Portfolio Manager removal
Removed the worksheet, editable exposure rows, comparison engine, private margin read, inventory and preview endpoints, IPC entries and dedicated tests. Inputs were transient. Shared holdings, positions and encrypted account/history storage remain.
