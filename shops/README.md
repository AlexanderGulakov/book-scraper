# Наявність книг у книгарнях

Раз на день перевіряє непродані книги в книгарнях і пише в Telegram про кожну зміну статусу.

## Запуск уперше

1. Переглянути `shops/data/Перевірка посилань.xlsx`, позначити хибні збіги «х», зберегти й закрити файл.
2. На ноутбуці:

       py -m pip install -r requirements.txt -r shops/requirements-local.txt
       py shops/sync.py

3. Перенести `WORKFLOW--move-to-.github-workflows-shops.yml` у `.github/workflows/shops.yml`, закомітити й запушити разом із `shops/` і `tests/test_shops.py`.
4. В Actions запустити «Bookshops availability» у режимі `dry-run` і переглянути в лозі, чи не з'явились «не читаються».
5. Запустити в режимі `normal`: перший прогін мовчазний, запам'ятовує поточні статуси.
6. Додати в cron-job.org щоденний `workflow_dispatch` для `shops.yml`.

## Readeat

З GitHub Actions не читається, тому його раз на день перевіряє `run-bookflea.bat` на ноутбуці (перший запуск Букфлі за день). Список таких книгарень: `HOME_ONLY` у `check.py`.

## Далі

Після купівлі чи продажу книг: `py shops/sync.py`.
