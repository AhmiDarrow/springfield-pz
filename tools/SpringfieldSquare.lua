-- Park Central Square is laid into the lots by tools/build_square.py: Lawrence
-- Halprin's 1970-74 plaza as it stood in July 1993 (brick, grass terraces,
-- the fountain on the east side, the pavilion, trees, flagpoles).
--
-- This file used to dress the Square at runtime (a stage, a stone ring and
-- tree rows, and it reset the floors). It stays as an empty module so a sync
-- replaces the old copy in installed mods instead of leaving it running.
-- Loaded from common/ only.
SpringfieldSquare = SpringfieldSquare or {}
SpringfieldSquare.retired = true
