# Release test results

Frozen 2026-12-15 at app commit `9ac9158`; run 2026-12-15 at `9ac9158`. Figures: 27. A value counts as read when the app reports it as given (not assumed) within 2% of the printed value.

| Domain | Figures | Figure found | Domain right | Main element right | Became live | Values read | Median seconds |
| --- | --- | --- | --- | --- | --- | --- | --- |
| circuit | 13 | 13 / 13 (100%) | 13 / 13 (100%) | 13 / 13 (100%) | 13 / 13 (100%) | 30 / 40 (75%) | 6.6 |
| optics | 9 | 9 / 9 (100%) | 9 / 9 (100%) | 8 / 9 (89%) | 8 / 9 (89%) | 0 / 4 (0%) | 8.1 |
| mechanics | 5 | 5 / 5 (100%) | 5 / 5 (100%) | 5 / 5 (100%) | 5 / 5 (100%) | 8 / 8 (100%) | 10.8 |
| all | 27 | 27 / 27 (100%) | 27 / 27 (100%) | 26 / 27 (96%) | 26 / 27 (96%) | 38 / 52 (73%) | 8.7 |

## Figures that did not fully work

| File | Domain | Found as | Live | Values missed | Reason |
| --- | --- | --- | --- | --- | --- |
| c02.jpg | circuit | circuit | yes | [6] |  |
| c03.jpg | circuit | circuit | yes | [0.25] |  |
| c05.jpg | circuit | circuit | yes | [3, 10, 5] |  |
| c07.jpg | circuit | circuit | yes | [3, 10, 5] |  |
| c10.png | circuit | circuit | yes | [1] |  |
| c11.png | circuit | circuit | yes | [3] |  |
| o01.png | optics | optics | no | [] | Check the optical element and its axis or rays. |
| o08.png | optics | optics | yes | [30, 23] |  |
| o09.png | optics | optics | yes | [30, 23] |  |
