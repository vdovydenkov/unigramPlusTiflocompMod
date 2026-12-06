from controlTypes import Role, State
from .cnf import conf
import re, os
import json

from addonHandler import getRunningAddons
import config
from keyboardHandler import KeyboardInputGesture
from NVDAObjects import NVDAObject
from tones import beep
import unicodedata
import winUser
from ui import message
from logHandler import log

# Прекомпилированная регулярка
_PATTERN = re.compile(r', (?:Получено|Отправлено|Received|Sent) (?:в|at) \d+:\d{2}')

# максимальная глубина обхода дерева объектов, чтобы не улететь в бесконечную рекурсию
_MAX_SEARCH_DEPTH = 40

def isItemInSettingsPanel(x):
	# Кнопка "Мой профиль" имеет тот же UIAid 'Profile', что и профиль чата, поэтому проверяем отдельно вместе с именем
	# Часть кнопок с пустым UIAid, поэтому проверяем через имя
	t = x.name=='Мой профиль' and UIAid(x,'Profile') or x.role==Role.BUTTON and x.name in ('Telegram Premium', 'Мои звёзды', 'Telegram для бизнеса', 'Отправить подарок', 'Задать вопрос', 'Вопросы о Telegram', 'Возможности Telegram', 'Политика конфиденциальности',)
	return t or UIAid(x, 'AddAccount', 'PremiumGifting', 'Appearance', 'Privacy', 'Notifications', 'Data', 'PowerSaving', 'Folders', 'Sessions', 'Language', 'Advanced') or UIAid(x.parent, 'Accounts')

def cutMessage(messageName: str) -> dict:
		# возвращает словарь, в поле 'body' текст сообщения, а в поле 'tail' - хвост
	lastStart = None
	for m in _PATTERN.finditer(messageName):
		lastStart = m.start()
	if lastStart is not None:
		tailStart = lastStart + 2  # хвост начинается после ', '
		return {
			'body': messageName[:lastStart],
			'tail': messageName[tailStart:]
		}
	return {
		'body': messageName,
		'tail': ''
	}

def loadIgnoreList():
	userConfigPath=config.getUserDefaultConfigPath()
	filePath = os.path.join(userConfigPath, 'UnigramIgnoreList.json')
	# раньше была опечатка в имени файла, поэтому делаю переименование, в будущих версиях уберу
	typo_filePath = os.path.join(userConfigPath, 'UnigramIgrnoreList.json')
	# переименовываем старый файл только если нового ещё нет: os.rename на Windows падает, если цель существует
	if os.path.isfile(typo_filePath) and not os.path.exists(filePath):
		try:
			os.replace(typo_filePath, filePath)
		except OSError:
			log.error('Не удалось переименовать старый файл списка игнорирования', exc_info=True)
	try:
		with open(filePath, 'r', encoding='utf-8') as file:
			x = json.load(file)
	except (OSError, ValueError):
		x = []
	if not isinstance(x, list):
		x = []
	return x

def saveIgnoreList(x):
	userConfigPath = config.getUserDefaultConfigPath()
	filePath = os.path.join(userConfigPath, 'UnigramIgnoreList.json')
	try:
		with open(filePath, 'w', encoding='utf-8') as file:
			json.dump(x, file, ensure_ascii=False, indent=4)
	except OSError:
		log.error('Не удалось сохранить список игнорирования', exc_info=True)


# Значения по умолчанию и допустимые диапазоны для звуковых сигналов.
# Ключ -> (имя настройки частоты, имя настройки длительности, частота по умолчанию, длительность по умолчанию)
_BEEP_PRESETS = {
	'link': ('linkHz', 'linkMs', 130.8, 20),
	'reactions': ('reactionsHz', 'reactionsMs', 200, 20),
	'search results': ('searchResultsHz', 'searchResultsMs', 4000, 1),
}


def bp(x=None):
	"""Короткий звуковой сигнал. x — имя пресета из настроек или None для сигнала по умолчанию."""
	hz, ms = 333, 33
	preset = _BEEP_PRESETS.get(x)
	if preset is not None:
		hzKey, msKey, defaultHz, defaultMs = preset
		try:
			hz = float(conf.get(hzKey))
			ms = int(conf.get(msKey))
		except (TypeError, ValueError):
			hz, ms = defaultHz, defaultMs
		if not (0 < hz <= 20000) or not (0 < ms <= 10000):
			hz, ms = defaultHz, defaultMs
	beep(hz, ms)

# для функции cleanStringFromSmiles Создаём frozenset один раз при загрузке модуля — в нем быстрее ищется
forbiddenChars = frozenset({
	"‼️", '§', '¶', '†', '‡', '•', '¿', '¡', '‖', '¦', '⁂', '⸸', 'ˋ', 'ˊ', '˜', '⌐', '⌿', '⁁', '※', '❖', '⁕', '⁘', '⸮',
	'⸰', '⸶', '⁖', '⁗', '⁘', '⁙', '⁚', '⁛', '⁜', '⁝', '⁞', ' ', '⁠', '⁡', '⁢', '⁣', '⁤', '⁥', '⁦', '⁧', '⁨', '⁩', '⁪', '⁫',
	'⁬', '⁭', '⁮', '⁯', '⁰', 'ⁱ', '⁲', '⁳', '⁴', '⁵', '⁶', '⁷', '⁸', '⁹', '⁺', '⁻', '⁼', '⁽', '⁾', 'ⁿ', '₀', '₁', '₂', '₃',
	'₄', '₅', '₆', '₇', '₈', '₉', '₊', '₋', '₌', '₍', '₎', '₏', 'ₐ', 'ₑ', 'ₒ', 'ₓ', 'ₔ', 'ₕ', 'ₖ', 'ₗ', 'ₘ', 'ₙ', 'ₚ', 'ₛ',
	'ₜ', '₝', '₞', '₟', '‗', '․', '‥', '‧', '‰', '‱', '′', '″', '‴', '‵', '‶', '‷', '‸', '‹', '›', '※', '‼', '‽', '‾', '‿',
	'⁍', '⁎', '⁏', '⁐', '⁑', '⁒', '⁓', '⁔', '⁕', '⸱', '⸲', '⸳', '⸴', '⸵', '⸶', '⸷', '⸸', '⸹', '⸺', '⸻', '⸼', '⸽', '⸾',
	'⸿', '⹀', '⹁', '⹂', '⹃', '⹄', '⹅', '⹆', '⹇', '⹈', '⹉', '⹊', '⹋', '⹌', '⹍', '⹎', '⹏', 'ꝛ', 'Ꝝ', 'ꝝ', 'Ꝟ', 'ꝟ',
	'Ꝡ', 'ꝡ', 'Ꝣ', 'ꝣ', 'Ꝥ', 'ꝥ', 'Ꝧ', 'ꝧ', 'Ꝩ', 'ꝩ', 'Ꝫ', 'ꝫ', 'Ꝭ', 'ꝭ', 'Ꝯ', 'ꝯ', 'Ꞑ', 'ꞑ', 'Ꞓ', 'ꞓ', 'ꞔ', 'ꞕ',
	'Ꞗ', 'ꞗ', 'Ꞙ', 'ꞙ', 'Ꞛ', 'ꞛ', 'Ꞝ', 'ꞝ', 'Ꞟ', 'ꞟ'
})

# Один раз компилируем выражение: набор разрешённых символов
_SMILES_ALLOWED = re.compile(r'[\w\s\.,!?;:()\[\]{}<>"\'`«»~@#$%^&*+\-=\|\\/–—]', re.UNICODE)


def cleanStringFromSmiles(s):
	# в этой версии удаляются не только смайлы, но все символы, кроме букв, знаков препинания и прочих нормальных символов
	# \w — буквы (включая русские), цифры и подчёркивание
	# \s — любые пробельные символы (включая \n, \t, \r и т.д.)
	# [] — знаки препинания и символы с клавиатуры
	if not s:
		return s
	return ''.join(_SMILES_ALLOWED.findall(s))

def cleanFromLatinFakes(inputString):
	# Заменяет латинские буквы на аналогичные по написанию русские
	
	# Словарь соответствий латинских букв русским
	mapping = {
		'a': 'а', 'b': 'ь', 'c': 'с', 'e': 'е', 'g': 'д', 
		'h': 'н', 'k': 'к', 'l': '1',
		'm': 'м', 'n': 'п', 'o': 'о', 'p': 'р', 
		'r': 'г', 't': 'т', 'u': 'и', 
		'w': 'ш', 'x': 'х', 'y': 'у', 
		# Прописные буквы
		'A': 'А', 'B': 'В', 'C': 'С', 'E': 'Е', 
		'H': 'Н', 'K': 'К', 
		'M': 'М', 'O': 'О', 'P': 'Р', 
		'T': 'Т', 
		'W': 'Ш', 'X': 'Х', 'Y': 'У'
	}
	
	result = []
	for char in inputString:
		# Если символ есть в словаре, заменяем, иначе оставляем без изменений
		result.append(mapping.get(char, char))
	
	return ''.join(result)

_MONTHS = (
	'января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря'
	'|january|february|march|april|may|june|july|august|september|october|december'
)
_DATE_LABEL = re.compile(
	fr'^(?:\d{{1,2}}\s+)?(?:{_MONTHS})(?:\s+\d{{1,2}})?(\s+\d{{4}})?$',
	re.IGNORECASE
)


def isDateLabel(st: str) -> bool:
	return _DATE_LABEL.search(st) is not None


def test_isDateLabel():
	test_dates = [
		"13 ноября", "Января 23", "25 апреля 2023", "5 декабря 1998",
		"31 февраля",  # валидная по формату, но некорректная дата
		"март 15 2020",
		"1 января",  # без года
		"abc 123",  # не дата
	]
	for date in test_dates:
		if isDateLabel(date):
			print(f"'{date}' — соответствует формату даты")
		else:
			print(f"'{date}' — не соответствует формату даты")



def objectInfoString(obj: NVDAObject):
	if obj is None:
		return  'Object is None'
	return '; '.join([ obj.name if obj.name else 'No name', obj.role.name, getattr(obj, 'UIAAutomationId', 'No uid'), str(obj.childCount)])


# Модификаторы, которые нужно отпустить перед отправкой жеста
_MODIFIER_KEYS = (0x5B, 0x12, 0x11, 0x10)  # Win, Alt, Ctrl, Shift


def send(keyName):
	# сначала отпускаем клавиши-модификаторы, иначе жест может не дойти
	for vk in _MODIFIER_KEYS:
		winUser.keybd_event(vk, 0, 0x0002, 0)
	KeyboardInputGesture.fromName(keyName).send()


def searchTree(root, **traits):
	"""
	Вспомогательная утилита. Обход дерева с поиском заданных значений name, role и UIAAutomationId
	для UIAAutomationId именованный параметр при вызове указывать uid= , например searchTree(r, uid='ComposeButton')
	все три параметра name, role и uid не обязательные, если нет ни одного, возвращается None
	@param root: корневой объект, от которого производится поиск по происходящему из него дереву объектов
	@param traits: словарь, в котором задаются параметры поиска
	@return: возвращает найденный объект или None
	"""
	if not traits:
		return None
	# обход в ширину с ограничением глубины: рекурсия по всему UIA-дереву
	# Unigram может быть очень глубоким и раньше это приводило к заметным подвисаниям
	queue = [(root, 0)]
	while queue:
		node, depth = queue.pop(0)
		if node is None:
			continue
		if _matchesTraits(node, traits):
			return node
		if depth >= _MAX_SEARCH_DEPTH:
			continue
		try:
			children = node.children
		except Exception:
			continue
		for child in children:
			queue.append((child, depth + 1))
	return None


def _matchesTraits(node, traits):
	for k, v in traits.items():
		if k == 'name':
			if node.name != v:
				return False
		elif k == 'role':
			if node.role != v:
				return False
		elif k == 'uid':
			if not UIAid(node, v):
				return False
	return True


def searchByCondition(rootObj, cond):
	"""
		ищет объект в дереве объектов NVDA начиная с root
		в соответствии с заданной функцией-условием cond
		и возвращает найденный объект, или None
		Можно использовать любую функцию, принимающую один параметр - объект NVDAObject,
		и возвращающую bool. Или можно тут же задать соответствующее лямбда выражение
	@param rootObj: корневой объект, от которого производится поиск по происходящему из него дереву объектов
	@param cond: функция для проверки соответствия объекта
	@return: возвращает найденный объект или None
	"""
	queue = [(rootObj, 0)]
	while queue:
		node, depth = queue.pop(0)
		if node is None:
			continue
		try:
			if cond(node):
				return node
		except Exception:
			pass
		if depth >= _MAX_SEARCH_DEPTH:
			continue
		try:
			children = node.children
		except Exception:
			continue
		for child in children:
			queue.append((child, depth + 1))
	return None


# костыль для обхода конфликта с глобальным дополнением browsernav
BROWSERNAV_RUNNING = next((True for i in getRunningAddons() if i.name.lower() == "browsernav"), False)


def UIAid(x, *args):
	# Если работает дополнение browsernav, оно подмешивает свойство UIAAutomationId
	# в объекты, у которых его на самом деле нет, поэтому hasattr() там ведёт себя неверно.
	# Но обращаться к атрибуту без проверки нельзя: у большинства объектов его просто нет,
	# и это давало AttributeError на каждом вызове. Поэтому ловим исключение.
	if x is None:
		return False
	try:
		return x.UIAAutomationId in args
	except AttributeError:
		return False


# Секция для тестирования
if __name__ == '__main__':
	test_isDateLabel()
