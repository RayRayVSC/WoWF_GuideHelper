# cmangos classic-db: Stormwind spawns and patrols

Source: https://github.com/cmangos/classic-db , file `Full_DB/ClassicDB_1_12_1_z2815.sql.gz` (GPL v3).
Tables used: `creature`, `creature_template`, `creature_movement`, `creature_movement_template`.

The live server is NOT this database: positions can differ and some NPCs are missing. Use these files as hints.

| file | what |
|---|---|
| `sw_creatures.tsv` | all creature spawns inside the Stormwind map box |
| `patrol_points.tsv` | every way point of every Stormwind spawn that walks a path |

Coordinates: mx/my are Stormwind map percent (uiMap 1453): mx = (1722.9166 - worldY) / 1737.4999 * 100,
my = (-7995.8333 - worldX) / 1158.3333 * 100. z is world z in yards.
