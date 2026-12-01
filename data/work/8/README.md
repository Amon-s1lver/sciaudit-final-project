# Участник 2: рабочие материалы (не submission)

`inputs.jsonl` и `paper_sources.jsonl` скопированы из текущей ветки для claims `8_01`-`8_06`; ID и формулировки совпадают с текущим `data/submission/inputs.jsonl`.

`annotation_candidates.jsonl` содержит AI-assisted предварительную сверку MME-CoT. Это не ручная разметка, не записывает имя студента и не выдумывает затраченное время. Перед заполнением `data/submission/manual.jsonl` участник должен сам открыть оригинальный PDF и внести свои выводы и фактические минуты. Для `8_05` отдельно проверить reported stability -6.8 и отображённую разницу `56.8 - 63.8 = -7.0`.

`review_candidates.jsonl` содержит AI-assisted сверку `5_01`-`5_06` по оригинальной публикации CUB: https://aclanthology.org/2026.acl-long.1151.pdf. Это не `reviews.jsonl`: проверяющий студент должен подтвердить каждый claim по PDF, указать реальные ID автора/ревьюера и только затем внести запись в submission.

Ветка включает воспроизводимый скрипт `scripts/prepare_papers.py`, но локального `data/papers/8.json` здесь ещё нет. Для совпадения ID используй ровно указанную версию Poppler/pdftotext из `data/submission/paper_sources.jsonl`; не подменяй её файлом из старой распакованной папки.
