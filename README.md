# SciAudit

Проверяем утверждения из научных статей и сравниваем ручную проверку, один запрос LLM и агента. Агент разбирает утверждение, ищет фрагменты через BM25, выносит вердикт и перепроверяет его. Ответ содержит вердикт, объяснение и ID доказательств.

В наборе 18 утверждений: по шесть из CUB, MME-CoT и HellaSwag-Pro. Статьи 5 и 8 используются для разработки. Статья 26 остается контрольной. Полные тексты готовятся локально, исходные PDF проверяются по SHA-256.

Материалы готовы к сдаче: на 10 декабря 2026 года все 18 утверждений из трех статей покрыты сырыми и проверенными ответами, ручными оценками, независимыми ревью и согласованной финальной разметкой. Проверка полного комплекта и все 20 тестов проходят. Выполнены 120 задач на свежих субагентах `gpt-5.6-terra`; сырые ответы и 16 вариантов устойчивости сохранены. Итоговая accuracy вердиктов: baseline 14/18, агент 13/18. Результаты и ограничения описаны в [отчете](reports/report.md), происхождение запусков в [experiment.json](reports/experiment.json), итоговый статус участников в [командном плане](reports/team_tasks.md#что-осталось-к-сдаче-10-декабря-2026-года).

## Установка и данные

Нужны Python 3.10+ и Poppler с `pdftotext` в PATH. Для воспроизведения опубликованного эксперимента используется версия 23.13.0 и снимок источников из коммита `54b5a89`:

```bash
python -m pip install -r requirements.txt
python scripts/prepare_papers.py --source-revision 54b5a89
python scripts/robustness.py
python scripts/validate.py --kind input --path data/submission/inputs.jsonl
python -m unittest discover -s tests -v
```

Повторная подготовка устойчивости восстанавливает локальные тексты и сохраняет записи о проверке человеком в manifest. Если входы или состав вариантов изменились, скрипт требует новый `--output-dir`. Подробности извлечения: [data/papers/README.md](data/papers/README.md).

Для новых запусков команда закрепила Poppler 25.03.0 в текущем `paper_sources.jsonl`; его выбирает `python scripts/prepare_papers.py` без `--source-revision`. Для статей 5 и 8 тексты двух версий различаются. Перед использованием прежней разметки с новым извлечением проверьте содержимое блоков и их ID. Сохраненные прогнозы относятся к прежним хешам текстов.

## Запуск через API

Задайте `SCIAUDIT_MODEL` и `OPENAI_API_KEY` в окружении. Для другого провайдера задайте `SCIAUDIT_BASE_URL`, например URL с окончанием `/v1`, и `SCIAUDIT_API_KEY_ENV`, имя переменной с ключом. Сам ключ в команду и файлы не записывайте. Необязательные параметры: `SCIAUDIT_TIMEOUT` в секундах и `SCIAUDIT_SEED`, если провайдер его поддерживает. Температура API равна 0. Повторных запросов при ошибке нет.

```bash
python run.py --method retrieval --input data/submission/inputs.jsonl --output outputs/retrieval.jsonl
python run.py --method baseline --input data/submission/inputs.jsonl --output data/submission/llm_raw.jsonl
python run.py --method agent --input data/submission/inputs.jsonl --output data/submission/agent_raw.jsonl
```

Baseline делает один запрос на утверждение. Он передает целые блоки в исходном порядке, пока сериализованный список блоков помещается в `--context-chars` (по умолчанию 220000 символов, включая JSON). Агент делает три запроса: анализ, предварительный вердикт, self-check. Между первым и вторым локально работает BM25. По умолчанию `--top-k 8`.

## Запуск через ChatGPT или субагентов

```bash
python run.py --method baseline --backend exchange --model gpt-5.6-terra --exchange outputs/baseline_exchange.jsonl --input data/submission/inputs.jsonl --output data/submission/llm_raw.jsonl
python run.py --method agent --backend exchange --model gpt-5.6-terra --exchange outputs/agent_exchange.jsonl --input data/submission/inputs.jsonl --output data/submission/agent_raw.jsonl
```

Код 2 означает ожидание ответов. В exchange-файле находятся `id`, `model`, `system`, `user`, `response`. Выполните каждый запрос в отдельном свежем контексте с выбранной моделью и запишите JSON-объект ответа в `response`. Не меняйте остальные поля. Для субагентов в `executor` сохраняются способ запуска, ID агента и запрошенная модель. Метка `--model` сама по себе не доказывает фактическую модель сервера.

Повторите команду. Она использует сохраненные ответы и выгрузит следующую группу запросов. Baseline требует одну группу из 18, агент три группы по 18. При ожидании частичный файл предсказаний не создается. Готовый ответ со сломанной схемой или выдуманным ID вызывает ошибку. Его нельзя молча исправлять и выдавать за исходный ответ модели.

Для браузера используйте `--backend browser` и честную метку выбранной модели. Историю других запросов в этот чат не добавляйте. Настройки браузера и API могут различаться, поэтому результаты разных способов запуска нужно сравнивать отдельно.

## Устойчивость и оценка

В `data/robustness/` находятся 16 вариантов восьми утверждений из статей 5 и 8. Для каждого отдельно меняется формулировка или форматирование статьи. При изменении форматирования сохраняются ID и последовательность непробельных токенов. Проверка всех вариантов завершена: перефразирования сопоставлены в русском переводе, правило форматирования одобрено участником и проверено кодом на каждом входе. В manifest записан проверяющий `participant_chat`. Статус сравнения `reviewed` относится к этой проверке; accuracy требует отдельной согласованной разметки.

```bash
python run.py --method agent --backend exchange --model gpt-5.6-terra --exchange outputs/robustness_exchange.jsonl --input data/robustness/inputs.jsonl --output data/robustness/predictions.jsonl
python scripts/score.py --pred data/submission/agent_raw.jsonl --manifest data/robustness/manifest.jsonl --variants data/robustness/predictions.jsonl
```

Основной эксперимент требует 72 модельных задач. Устойчивость агента добавляет 48. Итого 120. Точные температуры и seed при запуске субагентов недоступны; не приписывайте им настройки API.

До просмотра ответов моделей каждый участник вручную проверяет свои шесть утверждений и записывает фактические минуты в `manual.jsonl`. После независимого ревью команда заполняет `final_annotations.jsonl`. Исправления моделей хранятся отдельно в `llm_corrected.jsonl` и `agent_corrected.jsonl`.

```bash
python scripts/validate.py --kind prediction --path data/submission/agent_raw.jsonl --inputs data/submission/inputs.jsonl
python scripts/score.py --gold data/submission/final_annotations.jsonl --pred data/submission/llm_raw.jsonl --inputs data/submission/inputs.jsonl --corrected data/submission/llm_corrected.jsonl
python scripts/score.py --gold data/submission/final_annotations.jsonl --pred data/submission/agent_raw.jsonl --inputs data/submission/inputs.jsonl --corrected data/submission/agent_corrected.jsonl
python scripts/check_submission.py --data-dir data/submission
```

Метрики показывают числитель и знаменатель. При нулевом знаменателе значение равно `null`. Наборы ID должны совпадать. Качество считается относительно согласованной финальной разметки. Время в corrected-файлах получено делением парных замеров пополам; раздельная скорость методов и экономия труда не оценивались.

Логи в `logs/` содержат параметры, хеши входов и кода, версию коммита, промежуточные решения и происхождение ответов. Секреты, обмены с полным текстом и локальные файлы статей не коммитятся. Итоговые предсказания и разметка находятся в `data/submission/`.
