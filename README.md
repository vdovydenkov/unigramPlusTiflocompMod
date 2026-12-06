# UnigramPlusTiflocompMod

Неофициальный форк дополнения **UnigramPlus** для скринридера [NVDA](https://www.nvaccess.org/),
предназначенный для повышения доступности мессенджера **Unigram** (и Telegram в целом).

Дополнение является модификацией UnigramPlusRussianMod, которая, в свою очередь,
основана на оригинальном UnigramPlus от Kostya Gladkiy.

## Возможности

* Быстрая навигация по чатам, сообщениям и спискам.
* Озвучивание событий: вход в чат, отправка, удаление и пересылка сообщений.
* Работа с голосовыми и видеосообщениями.
* Управление темами и закреплёнными сообщениями.
* Локализация интерфейса (русский, английский).

Подробное описание горячих клавиш и настроек — в файле
[`unigramPlusTiflocompMod/doc/ru/readme.md`](unigramPlusTiflocompMod/doc/ru/readme.md).

## Установка

1. Скачайте файл `unigramPlusTiflocompMod-<версия>.nvda-addon` со страницы
   [Releases](../../releases).
2. Откройте его — NVDA предложит установить дополнение.
3. Перезапустите NVDA.

## Совместимость

| Параметр | Значение |
|---|---|
| Минимальная версия NVDA | 2021.2.0 |
| Проверено на NVDA | 2026.3.2 |
| Лицензия | GNU GPL v2 |

## Структура репозитория

```
unigramPlusTiflocompMod/     исходный код дополнения
├── appModules/              модули приложений (Unigram, Telegram)
├── GlobalPlugins/           глобальный плагин дополнения
├── doc/                     документация
├── locale/                  переводы (.po)
├── manifest.ini             манифест дополнения
└── installTasks.py          задачи при установке
```

## Сборка

Дополнение собирается стандартными средствами NVDA
(`scons` из репозитория [nvda](https://github.com/nvaccess/nvda)) либо упаковкой
каталога `unigramPlusTiflocompMod` в zip-архив с расширением `.nvda-addon`.

## Лицензия

Распространяется на условиях **GNU General Public License v2**.
Полный текст — в файле [`unigramPlusTiflocompMod/COPYING.txt`](unigramPlusTiflocompMod/COPYING.txt).

## Благодарности

* Kostya Gladkiy — автор оригинального UnigramPlus.
* Igor — автор UnigramPlusRussianMod.
* Сообщество NVDA за помощь и обратную связь.
