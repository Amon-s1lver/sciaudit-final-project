# SciAudit

Командный проект по проверке научных утверждений по полному тексту статьи. Сравниваем ручную разметку, однопроходную LLM и агента с отдельными этапами поиска, вердикта и перепроверки.

- [Распределение задач и интерфейсы](reports/team_tasks.md)
- [Статьи, план и обязанности](reports/team_plan.md)
- [Подготовка текста CUB](data/papers/CUB.md)
- [Структура входов, прогнозов и разметки](schemas/)
- Синтетические данные для проверки находятся в `data/examples/`. Командные данные для сдачи собираются в `data/submission/`.

## Запуск поиска

Требуется Python 3.10 или новее. Из корня репозитория:

```bash
python -m pip install -r requirements.txt
python run.py --method retrieval --input data/examples/inputs.jsonl --output outputs/demo-retrieval.jsonl
```

Режим `retrieval` возвращает ранжированные ID и оценки BM25. Для поиска по CUB сначала [соберите локальный JSON](data/papers/CUB.md), затем запустите ту же команду с `--input data/submission/inputs.jsonl`.

## Модельные прогоны

Команды после интеграции клиентского кода, baseline, verification и self-check:

```bash
python run.py --method baseline --input data/submission/inputs.jsonl --output outputs/llm_raw.jsonl
python run.py --method agent --input data/submission/inputs.jsonl --output outputs/agent_raw.jsonl
```

Оба режима используют одну модель, задаваемую через `SCIAUDIT_MODEL`. Настройки провайдера и ключ передаются через переменные окружения. По умолчанию агент берёт до восьми кандидатов, baseline использует до 220 000 символов статьи. Параметры меняются через `--top-k` и `--context-chars`. JSONL с трассировкой пишется в `logs/`, путь можно задать через `--log`. Храните сырые прогоны отдельно от человеческих исправлений.

Вход содержит `claim.text`, `paper_id`, `article_path` и `instance_id`. Ссылки модели на evidence указывают на `bid` из блоков статьи. Проверка комплектности и метрики входят в задачи участников 2 и 3.
