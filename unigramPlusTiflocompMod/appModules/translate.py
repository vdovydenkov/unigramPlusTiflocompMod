from tones import beep
from logHandler import log

# по умолчанию считаем язык юниграма русским
DEFAULT_LANG = 'ru'

# Кнопка "Дополнительные параметры"
translateMap = {
	'Русский': {'en':'English', 'es': 'Español', 'tr': 'Turkish'},
	'Поиск': {'en':'Search', 'es': 'Buscar', 'tr': ''},
	'Получено': {'en': 'Received', 'es': 'Recibido'},
	'Отправлено': {'en': 'Sent', 'es': 'Enviado'},
	'Настройки': {'en': 'Settings'},
	'Плеер закрыт': {'en': 'The player closed'},
	'Архив': {'en': 'Archive'},
	'Избранное': {'en': 'Saved messages'},
	'Контакты': {'en': 'Contacts'},
	'Видео': {'en': 'Video'},
	'Фотография': {'en': 'Photo'},
	'Включен режим сообщения без смайлов': {'en': 'No emoji in messages mode enabled'},
	'Режим сообщения без смайлов отключен': {'en': 'No emoji in messages mode disabled'},
	'Включен режим заголовки без смайлов': {'en': 'No emoji in headers mode enabled'},
	'Режим заголовки без смайлов отключен': {'en': 'No emoji in headers mode disabled'},
	'Кнопки для комментариев нет': {'en': 'No button for comments'},
	'Комментарии': {'en': 'Comments'},
	'Стоп': {'en': 'Stop'},
	'Кнопка не найдена': {'en': 'button not found'},
	'Нет воспроизведения': {'en': 'No playback'},
	'Нет воспроизведения голосового': {'en': 'No voice message playback'},
	'Нет открытого чата': {'en': 'No open chat'},
	'Нет открытого профиля': {'en': 'No open profile'},
	'Нет списка тем': {'en': 'No list of topics'},
	'Список папок не найден': {'en': 'Chat folder list not found'},
	'Список чатов пуст': {'en': 'The chat list is empty'},
	'Список чатов не найден': {'en': 'Chat list not found'},
	'Этот чат пустой': {'en': 'This chat is empty'},
	'Установлена по умолчанию': {'en': 'Installed by default'},
	'Отслеживание активности чата включено': {'en': 'Chat activity tracking is enabled'},
	'Отслеживание активности чата выключено': {'en': 'Chat activity tracking is disabled'},

	'Звонок недоступен': {'en': 'Call unavailable'},
	'Видео звонок недоступен': {'en': 'Video call not available'},
	'Вы в эфире': {'en': "You're on the air"},
	'микрофон включен': {'en': 'Microphone on'},
	'Микрофон выключен': {'en': 'Microphone off'},
	'Камера включена': {'en': 'Camera on'},
	'Камера выключена': {'en': 'Camera off'},
	'Это сообщение не содержит текста': {'en': 'This message does not contain text'},
	'Поле ввода сообщения не найдено': {'en': 'Message input field not found'},
	'Меню навигации отсутствует': {'en': 'Navigation menu not available'},
	'Запись голосового сообщения невозможна, пока поле ввода не пусто': {'en': 'Voice message recording is not possible until the input field is empty'},
	'Запись видео': {'en': 'Video recording'},
	'Окно видеочата': {'en': 'Video chat window'},
	'Окно звонка': {'en': 'Call window'},
	'Основное окно': {'en': 'Main window'},
	'Озвучивать заголовок в конце сообщения': {'en': 'Announce the title at the end of the message'},
	'Озвучивать заголовок в начале сообщения': {'en': 'Announce the title at the begin of the message'},
	'Закрепленные': {'en': 'Pinned'},
	'Отмена ответа': {'en': 'Cancel the response'},
	'Отмена редактирования': {'en': 'Undo edits'},
	'Для отмены записи фокус должен быть в чате': {'en': 'To cancel the recording, the focus must be in the chat'},
	'Выключить звук': {'en': 'Mute on'},
	'Включить звук': {'en': 'Mute off'},
	'Изображение скопировано': {'en': 'The image is copied'},
	'Окно трансляции не найдено': {'en': 'Broadcast window not found'},
	'Сейчас ничего не воспроизводится': {'en': 'Nothing is playing right now'},
	'Это сообщение уже преобразовано в текст': {'en': 'This voice message is already converted to text'},
	'Уже идёт преобразование этого голосового сообщения': {'en': 'Converting this voice message is already in process'},
	'Преобразование начато': {'en': 'Conversion started'},
	'Автоматическое чтение сообщений включено': {'en': 'Automatic reading of messages is enabled'},
	'Автоматическое чтение новых сообщений выключено': {'en': 'Automatic reading of new messages is disabled'},
	'Текст не найден': {'en': 'Text not found'},
	'Нет следующей реакции': {'en': 'No more reactions'},
	'Нет следующего упоминания': {'en': 'No more mention'},
	'Изменено': {'en': 'Modified'},
	'Без изменений': {'en': 'Not modified'},
	'Найдено ': {'en': 'Found '},
	'Следующий результат поиска отсутствует': {'en': 'No next search result'},
	'Предыдущий результат поиска отсутствует': {'en': 'No previous search result'},
	'Текст сообщения': {'en': 'Message text'},
	'Текст статьи': {'en': 'Article text'},
	'Статистика': {'en': 'Statistics'},
	'Поделились непублично': {'en': 'Private Shares'},
	'Изменить': {'en': 'Edit'},
	'Изменить сортировку': {'en': 'Change sorting'},
	'Удалить': {'en': 'Delete'},
	'Отмена': {'en': 'Cancel'},
	'Готово': {'en': 'Done'},
	'Загрузка': {'en': 'Download'},
	'Отсутствует файл справки': {'en': 'No help file'},
	'Соединение': {'en': 'Connecting'},
	'Объяснение: ': {'en': 'Explanation: '}, # Текст с объяснением в викторинах
	'Записать': {'en': 'Record'}, # Запись голосовых сообщений
	'завершить': {'en': 'end'}, # кнопка завершения звонка
	'Дополнительные параметры': {'en': 'More options'},
	'%url и %key скопированы в буфер обмена': {'en': '%url and %key copied to clipboard'},
	# регулярные выражения для реализации расширенного функционала
	# переход по непрочитанным чатам в списке чатов по control + стрелки вверх/вниз
	# r'' обязателен: без него Python выдаёт SyntaxWarning "\d is an invalid escape sequence",
	# а в будущих версиях '\d' перестанет работать как regex-класс цифры.
	# Это ключи словаря, поэтому r'' не меняет их значение, но убирает предупреждение.
	r'\d+\sнов(ых|ое) сообщени[йяе],\s': {'en': r'\d+\snew messages?,\s'},
	# переход по чатам с упоминаниям в списке чатов по control + alt + стрелки вверх/вниз
	r'\d+\sупоминани[йяе],\s': {'en': r'\d+\smentions?,\s'},
	# для идентификации диалога удаления сообщений
	'сообщени': {'en': 'message'},
	# script_sayMessageTail
	'выбрано': {'en': 'selected'},
	'зменено': {'en': 'edited'},
	'Отложенная отправка': {'en': 'Scheduled Messages'},
	'': {'en': ''},
}
MESSAGES_BUTTONS_LABEL = {
	'Сегодня': {'en': 'Today'},
	'Непрочитанные сообщения': {'en': 'Unread Messages'},  # Кнопка "Непрочитанные сообщения" в чатах и каналах
	' добавил(а)': {'en': ' added '},
	'  закрепил(а)' : {'en': ' pinned '},
	' вступил(а) ': {'en': ' joined '},
	' теперь в группе': {'en': ' joined the group'},
	' покинул(а) группу': {'en': ' left the group'},
	'Началась трансляция': {'en': 'Live stream started'},
	'Видеочат завершен': {'en': 'Video chat ended'},
	' начал(а) видеочат': {'en': ' started a video chat'},
	'Вы завершили видеочат': {'en': 'You ended the video chat'},
	' закрыл(а) тему': {'en': ' closed the topic'},
	' возобновил(а) тему': {'en': ' reopened the topic'},
	' изменил(а)': {'en': ' changed '},
	', Закреплён, ': {'en': ', Pinned, '},
}
translateMap.update(MESSAGES_BUTTONS_LABEL)


class Translator:
	currentMap = {}

	def __init__(self, lang='ru'):
		self.setLangMap(lang)

	def __call__(self, phrase):
		return self.currentMap.get(phrase, phrase)

	def findLangByPhrase(self, phrase):
		res = []
		for langMap in translateMap.values():
			for l, p in langMap.items():
				if p == phrase:
					res.append(l)
		return res

	def getCurrentMap(self):
		return self.currentMap

	def setLangMap(self, lang):
		self.currentMap = {p: t for p, t in [(key, translations.get(lang, '')) for key, translations in translateMap.items()] if t}

	def setLangByPhrase(self, phrase):
		# раньше здесь стоял голый `except:`, который глушил вообще всё.
		# Теперь явно обрабатываем случай, когда язык не найден.
		langs = self.findLangByPhrase(phrase)
		lang = langs[0] if langs else DEFAULT_LANG
		self.setLangMap(lang)


if __name__ == '__main__':
	print('Test')
	_tr = Translator()
	print(_tr.getCurrentMap())
	_tr.setLangByPhrase('Search')
	print(_tr.getCurrentMap())
