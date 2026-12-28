# -*- coding:utf-8 -*-
import core
import config
import threading
from  threading import Timer
import os, sys, re
import time
from time import sleep
import winsound
import addonHandler
import api
import braille
import braille.input
import vision
import inputCore
from utils.security import isRunningOnSecureDesktop
import appModuleHandler
from controlTypes import Role, State
import editableText
import globalVars
import  globalCommands
from keyboardHandler import KeyboardInputGesture
import languageHandler
from logHandler import log
import mouseHandler
from NVDAObjects import NVDAObject
from NVDAObjects.UIA import UIA, ListItem, MenuItem
from nvwave import playWaveFile
import queueHandler
from scriptHandler import script, getLastScriptRepeatCount
from speech import (
	cancelSpeech,
	sayAll,
	Spri
)
from speech import speak
from speech.commands import CallbackCommand
import synthDriverHandler
from tones import beep
import textInfos
import winUser
from ui import message


# sys.path.insert(0, ".")
from .commonUtils import *
from .cnf import conf, lang
from .data import *
from .text_window import *
from .translate import Translator
from .chat_aliases import chatAliases, openRenameChatDialog
_tr = Translator()
# регулярки прекомпилируем один раз, чтобы re-кэш не дёргался на каждое сообщение
reNewMessagesInChatLst = re.compile(r"^\d+(?:[\s,]\d+)* нов[а-я]{2} сообщени[а-я]$")
reMentionsInChatList = re.compile(r"^\d+(?:[\s,]\d+)* упоминани[а-я]$")
reNonDigit = re.compile(r"\D")
reURLQuerry = re.compile(r"(https?://\S+)\?[^\s,]+")
reReactionEmoji = re.compile(r'^(.+)reactionTypeEmoji.+"(.)".+', re.S)
reRecievedTime = re.compile(r', (?:Получено в|Received at) \d+:\d{2}')
reSentTime = re.compile(r', (?:Отправлено в|Sent at) \d+:\d{2}')
reStartsWithDigit = re.compile(r"^\d")

addonHandler.initTranslation()
baseDir = os.path.join(os.path.dirname(__file__), "media\\")

unreadMessagesButtonName='Новые'
accountWasJustSwitched=False
lastMessageFocus = None
messageWasJustForwarded=False
forwardingCanceled=False
muteMessage = False
folderWasJustSwitched=False
chatToSetFocus=None
chatWasJustEntered=False

endOfChatSoundFile = os.path.join(globalVars.appArgs.configPath, "UnigramEndOfChat.wav")
if not os.path.exists(endOfChatSoundFile ):
	endOfChatSoundFile =baseDir+"endOfChatDefault.wav"

def play(x):
	fileToPlay= baseDir+x
	if x=='end of chat sound':
		if conf.get("lastMessageSound"):
			fileToPlay=endOfChatSoundFile 
		else: return
	winsound.PlaySound(fileToPlay, winsound.SND_ASYNC)


# возвращает True, если x - последнее сообщение в чате, иначе False
def lastMessageInTheChat(x):
	# ВАЖНО: эта функция вызывается на каждое нажатие стрелки вниз в чате,
	# поэтому любое исключение здесь мгновенно засоряет лог NVDA и тормозит озвучку.
	# Раньше здесь падало с AttributeError, если список сообщений не найден
	# или в сообщении нет HeaderLabel, потому что next(..., None) возвращает None.
	try:
		m = x.appModule.getMessagesElement()
	except Exception:
		log.debugWarning("UnigramPlus: не удалось получить список сообщений", exc_info=True)
		return False
	if not m or not m.lastChild or not m.lastChild.firstChild:
		# списка сообщений нет, он пуст или у последнего элемента нет ребёнка
		return False
	try:
		a = cutMessage(x.originalName)['body']
		b = cutMessage(m.lastChild.firstChild.name)['body']
	except Exception:
		log.debugWarning("UnigramPlus: не удалось разобрать имя сообщения", exc_info=True)
		return False
	# иногда почему-то у одного и того же сообщения в конце слово "изменено" у a отрезано, а у b нет, поэтому нормализуем, для сравнения
	if a.endswith(', изменено'):
		a=a[:-10]
	if b.endswith(', изменено'):
		b=b[:-10]
	if a==b:
		return True
	# with open(r'C:\Users\a\AppData\Roaming\nvda\addons\unigramPlusRussianMod\appModules\z.txt', 'w', encoding='utf-8') as file:
		# file.write("a:\n"+a+"\n"+"b:\n"+b)
	# иногда почему-то в сообщении a в начале стоит имя чата и двоеточие с пробелом, поэтому нормализуем
	i=a.find(': ')
	if i != -1:
		# HeaderLabel может отсутствовать у системных сообщений, поэтому проверяем на None
		t=next((j for j in x.children if UIAid(j, 'HeaderLabel')), None)
		if t is not None and t.name==a[:i]:
			# message('kukukuku')
			if a[i+2:]==b:
				return True
			# в этом случае в a нет заголовка, что это ответ и так далее, поэтому из b берем только фрагмент после последнего CRLF
			# ВАЖНО: раньше здесь стояло '\rn' — это НЕ перевод строки, а два символа: CR и буква 'n'.
			# Такой подстроки в имени сообщения не бывает, rfind всегда возвращал -1,
			# и ветка не срабатывала никогда. Заменено на настоящий '\r\n'.
			j=b.rfind('\r\n')
			if j!=-1:
				return a[i+2:]==b[j+2:]
	return False

class MessagesContainer(UIA):
	# убираем мусорное объявление "список" в чате
	# (костыль для RHVoice: вместо пустой роли произносим «у», если включена настройка)
	roleText='у' if conf.get('kostylRHVoice') else ' '

class SendingFileWindow(UIA):
	def reportFocus(self):
		self.appModule.uploadingFile=True
		super().reportFocus()

	@script(gestures=['kb:Enter', 'kb:NumpadEnter', 'kb:Space'])
	def script_cancellingSendFileWindow(self, gesture):
		if api.getFocusObject().name=='Закрыть':
			self.appModule.uploadingFile=False
		gesture.send()
class ItemInSettingsPanel(UIA):
	@script(gestures=['kb:Enter', 'kb:NumpadEnter', 'kb:Space'])
	def script_locatingTheFirstMeaningfullItemAfterEntering(self, gesture):
		gesture.send()
		if UIAid(self.parent, 'Accounts') or UIAid(self, 'AddAccount') or self.role==Role.BUTTON and self.name in ('Telegram Premium', 'Отправить подарок', 'Задать вопрос', 'Вопросы о Telegram', 'Возможности Telegram', 'Политика конфиденциальности',):
			return
		t= getSettingsPanel()
		if t:
			t.setFocus()
		if self.name=='Оформление':
			send('Tab')
			send('Tab')
		elif self.name=='Папки с чатами':
			send('Tab')
		elif self.name=='Устройства':
			send('Shift+Tab')

class AddAccountButton(UIA):
	@script(gesture='kb:UpArrow')
	def script_moveToPreviousObject(self, gesture):
		send('Shift+Tab')

class AccountToChoose(ListItem):
	@script(gestures=['kb:Enter', 'kb:NumpadEnter', 'kb:Space'])
	def script_switchingAccounts(self, gesture):
		global accountWasJustSwitched
		accountWasJustSwitched=True
		gesture.send()

	@script(gesture='kb:DownArrow')
	def script_moveToNextItem(self, gesture):
		if self.next:
			gesture.send()
		else:
			send('Tab')


class ChatNameInTheOpenProfile():
	def reportFocus(self):
		message('Профиль '+self.previous.name)

class optionalMenuItemsWhenForwarding(MenuItem):
	@script(gestures=['kb:Enter', 'kb:NumpadEnter'])
	def script_pressingEnterAfterChoosingOptionalMenuItemAtForwarding(self, gesture):
		global messageWasJustForwarded
		messageWasJustForwarded=True
		gesture.send()

class chatItemInForwardDialog(ListItem):

	def reportFocus(self):
			n = chatAliases.get(self.name)
			if State.SELECTED in self.states:
				n = 'Выбрано. '+n
			message(n)

	@script(gesture='kb:Space')
	def script_pressingSpace(self, gesture):
		if State.SELECTED in self.states:
			message('Не выбрано')
		else:
			message('Выбрано')
		gesture.send()



	@script(gestures=['kb:Enter', 'kb:NumpadEnter'])
	def script_pressingEnterAfterChoosingChatAtForwarding(self, gesture):
		global messageWasJustForwarded, muteMessage
		gesture.send()
		if self.name != 'Избранное':
			# в Избранное пересылается по первому энтеру, в остальные надо нажимать второй
			sleep(0.1)
			gesture.send()
		messageWasJustForwarded=True

class FolderItem(ListItem):
	def _get_name(self):
		global folderWasJustSwitched
		s=self.firstChild.name
		if s.endswith('\r\n'):
			s = s[:-2]
		if self.childCount>1:
			s = s+'. '+self.lastChild.name
		if State.SELECTED in self.states and not folderWasJustSwitched:
			s = s+'. Открыта'
		if folderWasJustSwitched:
			folderWasJustSwitched=False
		self.states.discard(State.SELECTABLE)
		self.states.discard(State.SELECTED)
		return s

	@script(gestures=['kb:LeftArrow', 'kb:RightArrow'])
	def script_replaceVerticalArrowsWithHorizontal(self, gesture):
		if self.parent.parent.role==Role.DIALOG:
			gesture.send()
			return
		if 'left' in gesture.identifiers[0]:
			send('UpArrow')
		else:
			send('DownArrow')

	@script(gestures=['kb:Enter', 'kb:NumpadEnter'])
	def script_actionOnChoosingFolder(self, gesture):
		# если выбирается другая папка, чем активная, то удаляем кэшированный чат из кэша
		if State.SELECTED not in self.states:
			self.appModule.cache.clear("last focused chat")
		gesture.send()
		self.appModule.script_toChatList(None)

class ConnectingAnnounceMode(UIA):
	# если в настройках выбран режим "речь", то сюда не заходит
	def _get_name(self):
		if conf.get('announceConnecting')=='sound':
			play('connecting.wav')
		return ""

class LanguageRadioButton(UIA):
	@script(gestures=['kb:Enter', 'kb:NumpadEnter', 'kb:Space'])
	def script_changeLanguage(self, gesture):
		try:
			phrase = self.name.split(' ')[-1]
		except:
			phrase = 'Поиск'
		_tr.setLangByPhrase(phrase)
		send("space")

class DeleteChatButton(UIA):
	@script(gestures=['kb:Enter', 'kb:NumpadEnter', 'kb:Space'])
	def script_actionAfterChatDeletion(self, gesture):
		global chatToSetFocus
		gesture.send()
		play('delete.wav')
		if chatToSetFocus:
			chatToSetFocus.setFocus()
			chatToSetFocus=None

def _setFocusAfterDeletion(obj):
	try:
		obj.setFocus()
	except Exception:
		log.debugWarning("UnigramPlus: не удалось вернуть фокус после удаления сообщения", exc_info=True)

def findMessagesListForFocus():
	try:
		return next((o for o in getElements() if UIAid(o, 'Messages')), None)
	except Exception:
		return None

class DeleteMessageButton(UIA):
	@script(gestures=['kb:Enter', 'kb:NumpadEnter', 'kb:Space'])
	def script_actionAfterMessageDeletion(self, gesture):
		gesture.send()
		if UIAid(self, 'PrimaryButton'):
			# нажата кнопка Удалить
			play("delete.wav")
			target = self.appModule.messageToFocusAfterDeletion
			self.appModule.messageToFocusAfterDeletion = None
			if not target:
				target = findMessagesListForFocus()
			# Unigram переносит фокус в поле ввода уже после нашего жеста, поэтому возвращаем его с задержкой
			if target:
				core.callLater(150, _setFocusAfterDeletion, target)
		else:
			# нажата кнопка Отмена
			lastFocusObject = self.appModule.cache.get("last focus object")
			if lastFocusObject and lastFocusObject.location:
				lastFocusObject.setFocus()


class MuteFocus:
		def reportFocus(self):
			pass


class MessageInSearchResults(ListItem):
	# если сообщение – элемент списка всех найденных сообщений, который вызывается по Alt+I, то отрезаем название чата в начале каждого сообщения
	def _get_name(self):
		nameString = super()._get_name()
		backupName=nameString
		try:
			if conf.get('playSearchResultSound'):
				bp('search results')
			nameString = 'Голосовое' if '🎤 Голосовое сообщение' in self.lastChild.name else self.lastChild.name
			profile=self.appModule.cache.get("profile name")
			if profile and not profile.name.startswith(self.firstChild.next.name):
				# значит добавляем имя автора сообщения, потому что это не имя канала
				nameString =self.firstChild.next.name+'. '+nameString
			self.appModule.messageTailString =self.lastChild.previous.name[1:]
		except:
			nameString = backupName
		return nameString 


class ChatInSearchResults(ListItem):
	@script(gestures=['kb:Enter', 'kb:NumpadEnter', 'kb:Space'])
	def script_enterChatFromGlobalSearchResults(self, gesture):
		gesture.send()
		# если это новый чат из результатов поиска, то фокус улетает в панель папок, возвращаем в чат
		if self.childCount<=3:
			self.appModule.script_toLastMessage(None)

	def _get_name(self):
		# ставим фокус на навигатор, чтобы сработал перехват жеста Enter для скрипта выше
		if self != api.getFocusObject():
			self.setFocus()
		nameString = super()._get_name()
		backupName=nameString
		try:
			origTitle = self.children[1].name
			s = chatAliases.get(origTitle) + ', '
			if nameString.startswith('Канал, ') or nameString.startswith('Группа, ') or nameString.startswith('бот, '):
				if conf.get("voiceTypeAfterChatName")=="don'tVoice":
					nameString =s
				elif nameString.startswith('Канал, '):
					nameString = 'Канал, '+s
				elif nameString.startswith('Группа, '):
					nameString='Группа, '+s
				elif nameString.startswith('бот, '):
					nameString = 'бот, '+s
			else:
				i=nameString.find(', ')
				if i != -1:
					nameString = chatAliases.get(nameString[:i]) + ', '
			nameString = nameString+self.lastChild.name
		except:
			nameString=backupName
		return nameString


class TopicNameInFavoritesWhenGrouppedByTopics(ListItem):
	def _get_name(self):
		return self.children[1].name


def getInstantViewList(obj):
	"""Return the owning Instant View list, tolerating bounded layout wrappers."""
	try:
		if obj.role != Role.LISTITEM:
			return None
		host = obj.parent
		if not host or host.role != Role.LIST or not UIAid(host, 'ScrollingHost'):
			return None
		ancestor = host.parent
		for unused in range(6):
			if not ancestor:
				return None
			if ancestor.role == Role.TABCONTROL and UIAid(ancestor, 'Navigation'):
				return host
			ancestor = ancestor.parent
	except Exception:
		# UIA objects may disappear while focus is changing.
		pass
	return None


class EmptyNameOfListItem(ListItem):
	def _get_name(self):
		nativeName = super()._get_name()
		if nativeName:
			return nativeName
		try:
			if getInstantViewList(self) is None:
				return nativeName
			# RichTextBlock already includes its inline links: do not read them twice.
			# Nested list wrappers can contain several separate text blocks.
			first = self.firstChild
			pending = [(first, 0)] if first else []
			parts = []
			labels = []
			visited = 0
			while pending and visited < 128:
				node, depth = pending.pop()
				visited += 1
				sibling = node.next
				if sibling:
					pending.append((sibling, depth))
				text = node.name
				if node.role == Role.STATICTEXT and text and text.strip():
					parts.append(text.strip())
					continue
				child = node.firstChild if depth < 8 else None
				if child:
					pending.append((child, depth + 1))
				elif text and text.strip():
					labels.append(text.strip())
			return '\n'.join(parts or labels) or nativeName
		except Exception:
			# A disappearing/recycled UIA object must not break focus announcements.
			return nativeName


class MediaButton(UIA):

	@script(gestures=['kb:UpArrow', 'kb:DownArrow'])
	def script_quitMediaButtons(self, gesture):
		down = 'downArrow' in gesture.identifiers[0]
		try:
			o=self.parent
			while o: 
				if UIAid(o, 'Message_item') and o.parent.role==Role.LISTITEM and o.parent.parent.role in (Role.LIST, Role.WINDOW):
					break
				o=o.parent
		except:
			o=None
		if o:
			m=self.appModule.getMessagesElement()
			t=next((i for i in reversed(m.children) if i.name==o.parent.name), None)
			if t:
				i=m.children.index(t)
				tIndex = i+1 if down else i-1
				if 0 <= tIndex < len(m.children):
					m.children[tIndex].firstChild.setFocus()
				else:
					# текущее сообщение крайнее - либо первое, либо последнее
					if conf.get("lastMessageSound"):
						play('end of chat sound')
					gesture.send()
			else:
				# текущее сообщение почему-то не нашлось в списке сообщений
				gesture.send()
		else:
			# почему-то не нашелся родительский объект сообщения
			gesture.send()

	@script(gestures=['kb:LeftArrow', 'kb:RightArrow'])
	def script_nextMediaButton(self, gesture):
		left= 'leftArrow' in gesture.identifiers[0]
		# в некоторых сообщениях между вложениями встречаются другие элементы, поэтому перебираем все в поисках следующего вложения
		if self.role == Role.BUTTON and UIAid(self, 'Button') and UIAid(self.parent, 'Message_item') and UIAid(self.parent.parent, ''):
			base=self
		else:
			base=self.parent
		p = base.previous if left else base.next
		initial_p=p
		while p is not None and not (p.role==Role.LISTITEM or p.role==Role.BUTTON and UIAid(p, 'Button')):
			p = p.previous if left else p.next
		if p and p.role==Role.BUTTON:
			p.setFocus()
			return
		if p:
			t=next((i for i in p.children if i.role==Role.BUTTON and (UIAid(i, 'Overlay', 'Download') or i.name=='Загрузка')), None)
			if not t:
				t=next((i for i in p.children if i.role==Role.BUTTON and UIAid(i, 'Button')), None)
			if t:
				if t.parent.name.startswith('Видео, ') and UIAid(t, 'Overlay'):
					message(f'{_tr("Видео")}, ')
				else:
					message(t.parent.name)
				t.setFocus()
	def event_nameChange(self):
		# Подавляем озвучку слова "Пауза" при запуске музыкального файла
		if self.name=='Пауза' and self is api.getFocusObject():
			return
		super().event_nameChange()

	@script(gestures=['kb:Space', 'kb:Enter', 'kb:NumpadEnter'])
	def script_pressMediaButtonWithSpace(self, gesture):
		if self.name=='Загрузка':
			# блок для озвучки прогресса загрузки
			self.doAction()
			threading.Thread(target=self.appModule.playDownloadProgressIndication, args=(self,)).start()
			return
		elif self.name=='Отмена загрузки':
			self.appModule.downloadIndicatorFlag=False
			self.doAction()
			return
		if not self.parent.name.startswith('Музыка, '):
			# если вложение не музыка, то поднимаем флаг для возврата из медиаплеера
			self.appModule.focusAfterExitingFromVideoOrPhoto = self
		try:
			if UIAid(self, 'Overlay') and self.value in ('100 %', '100%') :
				self.previous.doAction()
				return
		except: pass
		gesture.send()


class MessageListItem(ListItem):

	UIAAutomationId = "Message_item"
	roleText=' '

	def _get_states(self):
		# убираем State.SELECTABLE из .states сообщения, чтобы NVDA не произносило впустую "Не выделено"
		# ВАЖНО: super()._get_states() лезет в UIA, а элемент к этому моменту может быть уже
		# уничтожен — тогда летит AttributeError: '...IAccessible' object has no attribute 'UIAElement'.
		# Это вызывалось из цикла обработки событий NVDA (core pump), поэтому ошибка шумела в логе.
		try:
			s = super()._get_states()
		except Exception:
			log.debugWarning("UnigramPlus: не удалось получить states сообщения", exc_info=True)
			return set()
		s.discard(State.SELECTABLE)
		return s

	def initOverlayClass(self):
		# сохраняем оригинальное имя сообщения в атрибуте originalName, потому что .name потом будет кастомизировано
		# ВАЖНО: обращение к .name идёт в UIA, а элемент к этому моменту может быть уже
		# уничтожен (окно закрывается, список перерисовывается). Тогда UIA бросает
		# AttributeError: '...IAccessible' object has no attribute 'UIAElement',
		# и NVDA пишет "Exception in initOverlayClass" в лог на каждый такой объект.
		try:
			self.originalName = self.name
		except Exception:
			self.originalName = ''
			log.debugWarning("UnigramPlus: не удалось прочитать имя сообщения в initOverlayClass", exc_info=True)
		try:
			self.positionInfo = self.parent.positionInfo
		except Exception:
			self.positionInfo = None

	scriptCategory = "UnigramPlusTiflocompMod"

	@script(gestures=['kb:Control+Shift+UpArrow', 'kb:Control+Shift+DownArrow'])
	def script_goToDateButton(self, gesture):
		if self.appModule.scrollMessages:
			return
		self.appModule.passDirection = 'upArrow' if 'up' in gesture.identifiers[0] else 'downArrow'
		def scrollWatchDog():
			# сторож для остановки перебора по паузе, если кнопка с датой не найдётся
			while self.appModule.scrollMessages:
				dt=time.time()-self.appModule.timeStamp
				if dt  > 2:
					self.appModule.scrollMessages=False
				else:
					sleep(0.1)
		self.appModule.scrollMessages=True
		self.appModule.timeStamp=time.time()
		send(self.appModule.passDirection)
		threading.Thread(target=scrollWatchDog).start()

	@script(description=_('Добавить отправителя в игнор-лист. '),gesture='kb:Alt+Shift+PageDown')
	def script_addToIgnoreList(self, gesture):
		i=self.name.find('\r\n')
		if not conf.get('messageHeaderAtTheEnd'):
			t=self.name[:i] if i != -1 else self.name
			if t.endswith('. '):
				t=t[:-2]
		else:
			j=self.name[i+2:].find('\r\n')
			t = self.name[i+2:] if j==-1 else self.name[i+2:i+2+j]
		if 1<len(t)<=64: 
			if t in self.appModule.ignoreList:
				message(t+ ' уже есть в списке игнорирования')
			else:
				self.appModule.currentIgnoredName=t
				self.appModule.ignoreList.append(t)
				saveIgnoreList(self.appModule.ignoreList)
				message('Игнорировать '+t)
				# Раз добавили кого-то в игнор-лист, значит автоматически включаем режим игнорирования. По умолчанию самый полный, но если уже был включен, то статус не меняем
				if not conf.get('ignoreStatus'):
					conf.set('ignoreStatus', 2)

	@script(gestures=['kb:End', 'kb:PageDown', 'kb:Control+End', 'kb:Control+PageDown', 'kb:Control+DownArrow', 'kb:Alt+End', 'kb:Alt+PageDown', 'kb:Alt+DownArrow', 'kb:Shift+End', 'kb:Shift+PageDown', 'kb:Shift+DownArrow'])
	def script_setPassDirectionDown(self, gesture):
		self.appModule.passDirection='DownArrow'
		gesture.send()

	@script(gestures=['kb:Home', 'kb:PageUp', 'kb:UpArrow', 'kb:Control+Home', 'kb:Control+PageUp', 'kb:Control+UpArrow', 'kb:Alt+Home', 'kb:Alt+PageUp', 'kb:Alt+UpArrow', 'kb:Shift+Home', 'kb:Shift+PageUp', 'kb:Shift+UpArrow'])
	def script_toStopContinuousReading(self, gesture):
		self.appModule.continuousChatReading=False
		self.appModule.passDirection='UpArrow'
		gesture.send()

	@script(description=_('Озвучить текст сообщения без латинских подмен. '), gestures=['kb:Alt+Shift+`', 'kb:Shift+Alt+Ё'])
	def script_utterMessageWithoutLatinFakes(self, gesture):
		self.appModule.continuousChatReading=False
		sleep(0.1)
		txt=next((i.name for i in self.children if UIAid(i, "TextBlock", "Message", "Question")), None)
		if txt:
			txt=cleanFromLatinFakes(txt)
			if txt:
				message(txt)

	@script(description=_('Открыть профиль отправителя. '), gesture='kb:F9')
	def script_openSenderProfile(self, gesture):
		self.appModule.continuousChatReading=False
		root = _getCoreWindow() or api.getForegroundObject()
		# t=next((i for i in root.children if UIAid(i, 'TextField')), None)
		# if not t:
			# значит мы не в чате, а в канале
			# return

		t=next((i for i in self.children  if UIAid(i, 'HeaderLabel')), None)
		if t and t.firstChild.role==Role.LINK:
			message('Профиль '+t.firstChild.name)
			self.appModule.isSkipName+=1
			t.firstChild.doAction()
			tt=searchTree(root, uid='BackButton')
			if tt:
				ttt =  next((i for i in tt.previous.children if UIAid(i, 'OpenChat')), None)
				if ttt:
					ttt.setFocus()
		else:
			message('Профиль не найден')

	@script(gesture="kb:space")
	def script_pressAttachmentButton(self, gesture):
		self.appModule.continuousChatReading=False
		messageStates = self.states
		gesture.send()
		def f():
			# оформлено в виде функции для запуска через timer, иначе не ловится изменения .states, которое нужно для того, чтобы отрабатывать выделение пробелом
			if self.states != messageStates:
				# значит мы в режиме выделения сообщений, запускать медиа не нужно
				return
			t = next((i for i in self.children if i.role==Role.BUTTON and i.name in ('Воспроизвести', 'Пауза', 'Загрузка') or UIAid(i, "Button")or i.role==Role.CHECKBOX and UIAid(i.firstChild, "Button")), None)
			if t and t.role==Role.CHECKBOX:
				t=t.firstChild
			if t:
				t.doAction()
				if '\r\nГолосовое сообщение, ' in self.originalName or '\r\n. Голосовое сообщение, ' in self.originalName or self.originalName.startswith('Голосовое сообщение, ') or self.originalName.startswith('Не прочитано. Голосовое сообщение, ') or '\r\n. Музыка, ' in self.originalName or '\r\nМузыка, ' in self.originalName or self.originalName.startswith('Музыка, ') or self.originalName.startswith('Не прочитано. Музыка, '):
					# если это голосовое или музыка, то просто ставим фокус обратно на сообщение, заодно заглушается слово "пауза"
					self.setFocus()
				elif '\r\nВидеосообщение, ' in self.originalName or '\r\n. Видеосообщение, ' in self.originalName or self.originalName.startswith('Видеосообщение, ') or self.originalName.startswith('Не прочитано. Видеосообщение, '):
					# это видеосообщение, поэтому тоже фокус обратно на сообщение и после загрузки нажимаем на кнопку Воспроизвести, чтобы заиграло сразу после загрузки, как голосовые
					self.setFocus()
					sleep(0.1)
					if t.name=='Отмена загрузки':
						def waitToPressPlayButton(attempt=0):
							if attempt >= 3000: return
							try:
								name = t.name
							except Exception:
								return
							if name == 'Воспроизвести':
								try:
									t.doAction()
									self.setFocus()
								except Exception:
									pass
								return
							if name != 'Отмена загрузки':
								return
							core.callLater(100, waitToPressPlayButton, attempt + 1)
						core.callLater(100, waitToPressPlayButton)
				elif '\r\nВидео, ' in self.originalName or '\r\n. Видео, ' in self.originalName or self.originalName.startswith('Видео, ') or '\r\nФотография, ' in self.originalName or '\r\n. Фотография, ' in self.originalName or self.originalName.startswith('Фотография, '):
					# если это видео или фото, взводим флаг для возвращения фокуса на сообщения при закрытии медиаплеера
					self.appModule.focusAfterExitingFromVideoOrPhoto = self
				elif t.name=='Загрузка':
					# если это не голосовое, видео или музыка, но кнопка Загрузка, то запускаем озвучку прогресса загрузки
					threading.Thread(target=self.appModule.playDownloadProgressIndication, args=(t,)).start()

		core.callLater(100, f)

	@script(description=_('Перейти к оригиналу пересланного сообщения: '), gesture="kb:CONTROL+LeftArrow")
	def script_goToForwardedMessage(self, gesture):
		self.appModule.continuousChatReading=False
		t=next((i for i in self.children if UIAid(i, 'ForwardHeader')), None)
		if t:
			t.doAction()

	@script(gestures=["kb:DELETE", 'kb:numpadDelete'])
	def script_focusOnDeleteConfirmationWindow(self, gesture):
		self.appModule.continuousChatReading=False
		t=self.parent
		while t:
			t=t.next
			if t and UIAid(t.firstChild, 'Message_item') and State.SELECTED not in t.firstChild.states:
				break
		if not t:
			t=self.parent
			while t:
				t=t.previous
				if t and UIAid(t.firstChild, 'Message_item') and State.SELECTED not in t.firstChild.states:
					break
		self.appModule.messageToFocusAfterDeletion =t
		gesture.send()
		elements = getElements()
		t=next((i for i in elements if i.role==Role.DIALOG and i.name=='Удалить сообщение'), None)
		if t:
			tt=next((i for i in t.children if UIAid(i, 'PrimaryButton') and i.name=='Удалить'), None)
			if tt:
				tt.setFocus()

	@script(description=_("Читать исходное сообщение, сообщение, на которое был дан ответ"), gesture="kb:leftArrow")
	def script_voice_answer(self, gesture):
		self.appModule.continuousChatReading=False
		answer = next((item for item in self.children if UIAid(item, "Reply")), None)
		if answer and answer.name == "":
			answer = answer.firstChild
		if getLastScriptRepeatCount() == 0 and answer:
			# отрезаем слово "сообщение" из Голосовое сообщение, если есть
			if answer.name.endswith(": Голосовое сообщение"):
				answer.name=answer.name.replace(": Голосовое сообщение", ": Голосовое", -1)
			try:
				if conf.get('messagesWithoutSmiles'):
					answer.name=cleanStringFromSmiles(answer.name)
				elif conf.get('headersWithoutSmiles'):
					i=answer.name.find(':')
					if i != -1:
						answer.name=cleanStringFromSmiles(answer.name[:i])+answer.name[i:]
			except: pass
			message(answer.name)
		elif getLastScriptRepeatCount() == 1 and answer:
			self.appModule.continuousChatReading=False
			# отключаем и после перехода восстанавливаем режим игнорирования, потому что иначе переход к ответу работает некорректно
			currentIgnoreMode = conf.get('ignoreStatus')
			conf.set('ignoreStatus', 0)
			try:
				answer.doAction()
			finally:
				conf.set('ignoreStatus', currentIgnoreMode)
		else:
			# ничего не нашли - не проглатываем стрелку, отдаём её приложению
			gesture.send()

	@script(description='Скопировать ссылку на сообщение. ', gesture='kb:Control+Alt+l')
	def script_copyMessageLink(self, gesture):
		self.appModule.continuousChatReading=False
		self.appModule.doNotUtterMessage=True
		self.appModule.activateOptionForMenu((menuIcons["copyLink"]), "Messages")

	@script(description=_("Редактировать сообщение"), gesture="kb:backspace")
	def script_edit_message(self, gesture):
		self.appModule.continuousChatReading=False
		self.appModule.activateOptionForMenu((menuIcons["edit"]), "Messages")

	@script(description=_("Ответить на сообщение"), gestures=["kb:Enter", 'kb:NumpadEnter'])
	def script_reply_to_message(self, gesture):
		self.appModule.continuousChatReading=False
		# у элементов списка участников в профиле чата уид тоже Message_item, поэтому там просто отправляем жест и ничего не делаем
		if UIAid(self.parent, 'ScrollingHost'):
			gesture.send()
			return
		# проверяем находимся ли в чате, то есть есть ли поле для ввода сообщения
		targetButton = self.appModule.cache.get("message box")
		if not targetButton or not targetButton.location or not targetButton.location.width:
			targetButton = False
			for item in reversed(getElements()):
				if item.role == Role.EDITABLETEXT and UIAid(item, "TextField"):
					targetButton = item
					self.appModule.cache.save("message box", item)
					break
		if targetButton :
			# поле ввода сообщения есть, значит находимся в чате, можно нажимать на кнопку "Ответить" в меню
			self.appModule.activateOptionForMenu((menuIcons["reply"]), "Messages")
			sleep(0.1)
			return

		# Если дошли сюда, значит находимся не в чате, а в канале. Проверяем есть ли кнопка для комментариев 
		tB = next((item for item in reversed(self.children) if item.role == Role.LINK and UIAid(item, "Thread") or item.role==Role.BUTTON and UIAid(item, 'ActionButton') and 'коммент' in item.name), None)
		if tB:
			# кнопка для комментариев под постом есть, значит нажимаем на нее
			message(tB.name)
			self.isSkipName = 1
			self.appModule.commentsButtonWasJustPressed=True
			tB.doAction()
			sleep(0.3)
			self.appModule.script_goToBeeginningOfCommentaries(None)
			# send(('downArrow'))
		else:
			message(_tr('Кнопки для комментариев нет'))

	@script(gesture='kb:DownArrow')
	def script_next_message(self, gesture):
		self.appModule.passDirection='DownArrow'
		gesture.send()
		if not conf.get("lastMessageSound"):
			return
		if lastMessageInTheChat(self):
			play('end of chat sound')
			
	@script(gesture="kb:RightArrow")
	def script_focusToTheFirstMediaButton(self, gesture):
		self.appModule.continuousChatReading=False
		obj=api.getFocusObject()
		if hasattr(obj.parent, 'UIAAutomationId') and UIAid(obj.parent, 'Message_item'):
			obj=obj.parent
		elif hasattr(obj.parent.parent, 'UIAAutomationId') and UIAid(obj.parent.parent, 'Message_item'):
			obj=obj.parent.parent 
		if UIAid(obj, 'Message_item'):
			t=next((i for i in obj.children if (UIAid(i, 'Overlay', 'Download') or i.name=='Загрузка') and i.role==Role.BUTTON), None)
			if not t:
				# t=next((i for i in obj.children if i.name in ('Воспроизвести', 'Открыть файл', 'Отмена загрузки') and i.role in (Role.BUTTON, Role.LINK) and UIAid(i, 'Button')), None)
				t=next((i for i in obj.children if UIAid(i, 'Button')), None)
			if not t:
				# если прикреплений несколько, то там такая структура
				for j in obj.children:
					t=next((i for i in j.children if (UIAid(i, 'Overlay', 'Download') or i.name=='Загрузка') and i.role==Role.BUTTON), None)
					if not t:
						# t=next((i for i in j.children if i.name in ('Воспроизвести', 'Открыть файл', 'Отмена загрузки') and i.role in (Role.BUTTON, Role.LINK) and UIAid(i, 'Button')), None)
						t=next((i for i in j.children if UIAid(i, 'Button')), None)
					if t:
						break
			if t:
				if t.parent.name.startswith('Видео, ') or UIAid(t, 'Overlay'):
					message(f'{_tr("Видео")}, ')
				elif t.parent.name.startswith('Фотография, '):
					message(f'{_tr("Фотография")}, ')
				elif not UIAid(t.parent.parent, 'Message_item'):
					pass
				else:
					message(t.parent.name)
				t.setFocus()
			else:
				# ищем есть ли кнопки бота или слайды, там такая структура
				for i in obj.children:
					if i.role==Role.LIST:
						# проверяем не кнопки ли это бота
						if UIAid(i, 'Markup') and i.childCount:
							i.firstChild.setFocus()
							return
						# если выше не вышли, значит проверяем не слайды ли это
						for j in i.children:
							for k in j.children:
								if UIAid(k, 'Button'):
									k.setFocus()
									return

class UnreadMessagesButton(MessageListItem):
	# укорачиваем имя кнопки "Непрочитанные сообщения"
	# наследуем от класса MessageListItem, чтобы воспользоваться его скриптом для автопрокрутки
	roleText=' '
	UIAAutomationId = "Message_item"
	def _get_name(self):
		return unreadMessagesButtonName
	@script(gestures=['kb:Control+Shift+UpArrow', 'kb:Control+Shift+DownArrow'])
	def script_startScrolling(self, gesture):
		self.script_goToDateButton(gesture)
		self.ttt()
class ChatListItem(ListItem):
	@script(gestures=['kb:CONTROL+DownArrow', 'kb:CONTROL+UpArrow', 'kb:CONTROL+Alt+DownArrow', 'kb:CONTROL+Alt+UpArrow'])
	def script_goToUnreadChat(self, gesture):
		if 'alt' in gesture.identifiers[0]:
			searchStr = _tr(r'\d+\sупоминани[йяе],\s')
		else:
			searchStr = _tr(r'\d+\sнов(ых|ое) сообщени[йяе],\s')
		forward = 'downArrow' in gesture.identifiers[0]
		o = self.next if forward else self.previous
		while o:
			if re.search(searchStr, o.name):
				o.setFocus()
				return
			o = o.next if forward else o.previous

	@script(gestures=['kb:Enter', 'kb:NumpadEnter'])
	def script_EnteringChatFromTheListOfChats(self, gesture):
		global chatWasJustEntered
		chatWasJustEntered=True
		self.appModule.lastEnteredChat=self
		try:
			if UIAid(self.simpleLastChild, 'Label') and int(self.simpleLastChild.name)>0:
				# значит в чате есть новые сообщения
				self.appModule.chatHasUnreadMessages=True
		except: pass
		gesture.send()

	@script(gestures=['kb:Shift+Delete', 'kb:Shift+numpadDelete'])
	def script_deleteChat(self, gesture):
		global chatToSetFocus
		chatToSetFocus = self.next if self.next else self.previous
		try:
			t=next((i for i in reversed(getElements()) if i.name=='Удалить' and i.previous.name=='В архив' and i.role==i.previous.role==Role.BUTTON), None)
		except:
			t=False
		if t:
			t.doAction()
			return
		self.appModule.activateOptionForMenu(menuIcons['delete'], "ChatsList")

	def _getOriginalChatTitle(self):
		try:
			return next((i.name for i in self.children if UIAid(i, "TitleLabel")), None)
		except Exception:
			return None

	@script(description=_("Переименовать отображение чата"), gesture="kb:F2")
	def script_renameChat(self, gesture):
		originalTitle = self._getOriginalChatTitle()
		if not originalTitle:
			message(_tr("Не удалось определить название чата"))
			return
		openRenameChatDialog(originalTitle)

class ExplanationCorrectAnswerInQuiz:
	def script_activateElement(self, gesture):
		gesture.send()
		try:
			s=next((i for i in getElements() if i.role==Role.WINDOW and i.name in ('Popup', 'Всплывающее окно') and hasattr(i, 'next') and i.next and i.next.role==Role.PROGRESSBAR and UIAid(i.next, 'State')), None)
			if s:
				s1=next((i for i in s.children if i.role==Role.GROUPING and UIAid(i, 'ContentRootGrid')), None)
				if s1:
					TextWindow(s1.firstChild.firstChild.name, "Объяснение: ", readOnly=False)
		except: pass

	__gestures = {
		"kb:enter": "activateElement",
		"kb:NumpadEnter": "activateElement",
		"kb:space": "activateElement",
	}


class CacheClass:
	# кэширование элементов
	_items = {}

	def get(self, key):
		id = api.getFocusObject().windowHandle
		try:
			return self._items[id][key]
		except: return False

	def save(self, key, obj):
		id = api.getFocusObject().windowHandle
		if id not in self._items:
			self._items[id] = {}
			# message('kuku добавили окно')
		# else: message('kuku обновили')
		# message(key)
		self._items[id][key] = obj

	def clear(self, key):
		id = api.getFocusObject().windowHandle
		if id in self._items:
			self._items[id].pop(key, None)

class Title_change_tracking:
	active = False
	pouse = False
	interval = .5
	cache = False


	@classmethod
	def _schedule(cls):
		# Раньше здесь был просто Timer(...).start() без сохранения ссылки.
		# Такой таймер невозможно было остановить, и после закрытия Unigram
		# цепочка тиков продолжала жить и дёргать уже мёртвые объекты.
		# Тики планируются через core.callLater (главный поток NVDA). Старые цепочки отсекаются
		# по номеру поколения _gen, поэтому повторный запуск не дублирует тики.
		cls._gen = getattr(cls, '_gen', 0) + 1
		core.callLater(int(cls.interval * 1000), cls.tick, cls._gen)

	@classmethod
	def stop(cls):
		cls.active = False
		cls._gen = getattr(cls, '_gen', 0) + 1

	@classmethod
	def tick(cls, gen=None):
		if gen is not None and gen != getattr(cls, '_gen', 0): return
		if not cls.active or cls.pouse: return
		try:
			title = cls.cache.get("profile name")
			if not title or not title.isInForeground:
				cls.pouse = True
				return False
			last_profile_name = cls.cache.get("last profile name") or ("",)
			if title.childCount > 1 and title.lastChild.name != last_profile_name[-1]:
				if title.firstChild.name == last_profile_name[0]:
					# Announce changes only if these changes are not related to switching to another chat
					text = title.lastChild.name
					queueHandler.queueFunction(queueHandler.eventQueue, message, text)
				new_title = [item.name for item in title.children]
				cls.cache.save("last profile name", new_title)
		except Exception:
			log.debugWarning("UnigramPlus: ошибка в Title_change_tracking.tick", exc_info=True)
		if cls.active and not cls.pouse:
			cls._schedule()

	@classmethod
	def toggle(cls, cache=False):
		if not conf.get("automatically announce activity in chats") or not cache:
			cls.cache = cache
			cls.active = True
			cls.pouse = False
			conf.set("automatically announce activity in chats", True)
			cls._schedule()
			return True
		else:
			cls.stop()
			conf.set("automatically announce activity in chats", False)
			return False

	@classmethod
	def restore(cls, cache=False):
		cls.pouse = False
		cls.active = True
		cls.cache = cache
		cls.cache.save("last profile name", None)
		cls._schedule()


class Chat_update:
	active = False
	pouse = False
	interval = .3
	app = False


	@classmethod
	def _schedule(cls):
		# см. комментарий в Title_change_tracking._schedule
		cls._gen = getattr(cls, '_gen', 0) + 1
		core.callLater(int(cls.interval * 1000), cls.tick, cls._gen)

	@classmethod
	def stop(cls):
		cls.active = False
		cls._gen = getattr(cls, '_gen', 0) + 1

	@classmethod
	def tick(cls, gen=None):
		if gen is not None and gen != getattr(cls, '_gen', 0): return
		if not cls.active or cls.pouse: return
		try:
			last_message = cls.app.getMessagesElement().lastChild
		except Exception:
			last_message = False
		if not last_message or not last_message.isInForeground:
			cls.pouse = True
			return False
		# The first item is the name of the chat in which the last message was recorded
		# The second item is the message index
		last_saved_message = cls.app.cache.get("last message") or ("", "")
		# If there is a problem getting the message index, terminate the function and call the next iteration
		try:
			last_message.positionInfo["indexInGroup"]
			last_message.positionInfo["similarItemsInGroup"]
		except Exception:
			cls._schedule()
			return
		if last_message.positionInfo["indexInGroup"] != last_saved_message[1] and last_message.positionInfo["indexInGroup"] == last_message.positionInfo["similarItemsInGroup"]:
			try:
				title = cls.app.cache.get("profile name").firstChild.name
			except Exception:
				title = False
			keywords = keywordsInMessages.get(conf.get("lang"), keywordsInMessages["en"])
			if ((title == last_saved_message[0]) or not title) and keywords[3] in last_message.name[-60:]:
				text = cls.app.actionMessageFocus(last_message.firstChild)
				queueHandler.queueFunction(queueHandler.eventQueue, message, text)
			try:
				new_message = (title, last_message.positionInfo["indexInGroup"])
				cls.app.cache.save("last message", new_message)
			except Exception:
				pass
		if cls.active and not cls.pouse:
			cls._schedule()

	@classmethod
	def toggle(cls, app=False):
		if not conf.get("automatically announce new messages") or not app:
			cls.active = True
			conf.set("automatically announce new messages", True)
			cls.app = app
			cls._schedule()
			return True
		else:
			cls.stop()
			conf.set("automatically announce new messages", False)
			return False

	@classmethod
	def restore(cls, app=False):
		cls.pouse = False
		cls.active = True
		cls.app = app
		cls.app.cache.save("last message", None)
		cls._schedule()


class EditableText(editableText.EditableText):

	def _get_name(self):
		# заглушаем фразу Text field
		return ' '

	def script_caret_moveByLine(self, gesture):
		if gesture.mainKeyName != "upArrow":
			return super().script_caret_moveByLine(gesture)
		info = None
		try:
			info = self.makeTextInfo(textInfos.POSITION_ALL)
		except Exception:
			pass
		if info and info.text == "":
			n=api.getNavigatorObject()
			if n.role==Role.LISTITEM and (n.name or '').startswith('/'):
				# значит выбираются кнопки бота, надо просто послать стрелку вверх
				send('upArrow')
				return
			if conf.get("action_when_pressing_up_arrow_in_text_field") == "to_messages":
				self.appModule.script_toLastMessage(None)
			else: message("")
			return
		return super().script_caret_moveByLine(gesture)


COREWINDOW_CLASS = "Windows.UI.Core.CoreWindow"

def _isUnnamedWrapper(obj):
	# безымянный контейнер (Custom/Pane/Group) без UIAutomationId, внутри которого лежат элементы интерфейса Unigram
	try:
		return (not getattr(obj, 'UIAAutomationId', '') and not obj.name
			and obj.role == Role.UNKNOWN and obj.childCount > 0)
	except Exception:
		return False

def _flattenWrappers(items, depth=0):
	# разворачиваем безымянные обёртки (с вложенностью до 3 уровней), возвращаем реальные элементы
	result = []
	for item in items:
		if depth < 3 and _isUnnamedWrapper(item):
			result.extend(_flattenWrappers(item.children, depth + 1))
		else:
			result.append(item)
	return result

def _getCoreWindow():
	# окно Unigram — дочерний CoreWindow у foreground (или сам foreground, если он уже CoreWindow)
	fg = api.getForegroundObject()
	if fg.windowClassName == COREWINDOW_CLASS:
		return fg
	for child in fg.children:
		if child.windowClassName == COREWINDOW_CLASS:
			return child
	return None

def getElements():
	try:
		cw = _getCoreWindow()
		if cw is None: return []
		return _flattenWrappers(cw.children)
	except Exception:
		return []

def getFirstItem():
	els = getElements()
	return els[0] if els else []


def isUnigramWindowAbove(obj, depth=4):
	# окно Unigram ищем среди предков, не завися от точного числа шагов .parent (безымянные Custom-обёртки)
	o = obj
	for _ in range(depth):
		o = o.parent if o is not None else None
		if o is None: return False
		try:
			if o.role == Role.WINDOW and o.name == 'Unigram': return True
		except Exception:
			return False
	return False

def isSettingsPanel(i):
	return i.role in (Role.PANE, Role.LIST) and UIAid(i, "ScrollingHost", "List", "") and (UIAid(i.previous, "DetailHeaderPresenter")  or i.location.width > 320)

def getSettingsPanel():
	# settingsPanel = next((i for i in getElements() if i.role in (Role.PANE, Role.LIST) and UIAid(i, "ScrollingHost", "List", "") and (UIAid(i.previous, "DetailHeaderPresenter")  or i.location.width > 320)), None)
	settingsPanel = next((i for i in getElements() if isSettingsPanel(i)), None)
	if not settingsPanel: 
		return False
	t=settingsPanel.simpleFirstChild
	if State.FOCUSABLE not in t.states:
		t=next((i for i in settingsPanel.children if State.FOCUSABLE in i.states), settingsPanel.simpleFirstChild)
	return t


def getContactsList():
	a = next((item for item in getElements() if item.role == Role.TABCONTROL and UIAid(item, "rpMasterTitlebar")), None)
	if not a: return False
	try:b = a.firstChild.next.lastChild.firstChild.next.next.next.next
	except: b = False
	if b: return b
	else: return False


def fixedDoAction(obj):
	p = obj.location.center
	oldX, oldY = winUser.getCursorPos()
	winUser.setCursorPos(p.x, p.y)
	mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTDOWN, 0, 0)
	mouseHandler.executeMouseEvent(winUser.MOUSEEVENTF_LEFTUP, 0, 0)
	winUser.setCursorPos(oldX, oldY)


class AppModule(appModuleHandler.AppModule):

	scriptCategory = "UnigramPlusTiflocompMod"

	chatHasUnreadMessages=False
	backOnPlace=False
	upArrowOnEnteringChatWasSent=False
	downArrowOnEnteringChatWasSent=False
	sayNeprochitannye=False
	commentsButtonWasJustPressed=False
	voiceToVideoRecordingModeWasJustSwitched=False
	uploadingFile=False
	downloadIndicatorFlag=False
	downloadProgress=''
	doNotUtterMessage=False
	goToEndButtonWasJustPressed=False
	ignoreList=loadIgnoreList()
	currentIgnoredName=None
	passDirection='DownArrow'
	reachedEndOfChat=True
	scrollMessages=False
	timeStamp=None
	continuousChatReading=False
	_articleReading = None
	_articleMoveTimer = None
	_readingSession = None
	_readingInputRegistered = False
	_readingStoppedOnEscape = False
	applicationsKeyPressed = False
	messageTailString=""
	lastEnteredChat=None
	lastTabDirection = 'Shift+Tab'
	tabWasJustPressed=False
	lastPressedArrow=None
	chooseCount=0
	chooseFalseCount=0
	adminLabel=None
	messageToFocusAfterDeletion=None
	profile_panel_element = False
	isDelete = False
	isOpenProfile = False
	isSkipName = 0
	menuChoiceName = False
	focusAfterExitingFromVideoOrPhoto = None

	def appVersionNotLessThan(self, s):
		# возвращает True, если текущая версия юниграма не меньше, чем s. А если меньше, или если длины строк номеров версий разные, то возвращает False.
		v=self.productVersion.split('.')
		d=s.split('.')
		if len(v) != len(d):
			return False
		try:
			return tuple(int(x) for x in v) >= tuple(int(x) for x in d)
		except Exception:
			return False

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		synthDriverHandler.synthDoneSpeaking.register(self.readNextMessage)
		self.cache = CacheClass()
		if conf.get("automatically announce new messages") and not Chat_update.active: Chat_update.restore(self)
		if conf.get("automatically announce activity in chats") and not Title_change_tracking.active: Title_change_tracking.restore(self.cache)
		self.app_version = self.productVersion
		if not globalVars.appArgs.secure and not isRunningOnSecureDesktop():
			try:
				inputCore.decide_executeGesture.register(self._observeReadingGesture)
				self._readingInputRegistered = True
			except Exception:
				# Do not enable automatic input without a working cancellation observer.
				try:
					inputCore.decide_executeGesture.unregister(self._observeReadingGesture)
				except Exception:
					pass
				log.debugWarning('UnigramPlus: reading input observer unavailable', exc_info=True)

	def terminate(self):
		self._stopContinuousReading()
		if self._readingInputRegistered:
			self._readingInputRegistered = False
			try:
				inputCore.decide_executeGesture.unregister(self._observeReadingGesture)
			except Exception:
				log.debugWarning('UnigramPlus: reading input observer cleanup failed', exc_info=True)
		synthDriverHandler.synthDoneSpeaking.unregister(self.readNextMessage)
		# останавливаем фоновые таймеры, иначе они продолжат тикать после закрытия Unigram
		Chat_update.stop()
		Title_change_tracking.stop()
		self._recognitionToken = getattr(self, '_recognitionToken', 0) + 1
		super().terminate()

	def event_appModule_loseFocus(self):
		self._stopContinuousReading()

	def _stopContinuousReading(self, fromInput=False):
		# Also called on the input thread: invalidate ownership before any queued work.
		self._readingSession = None
		self._articleReading = None
		self.continuousChatReading = False
		timer = self._articleMoveTimer
		self._articleMoveTimer = None
		if timer is not None:
			if fromInput:
				queueHandler.queueFunction(queueHandler.eventQueue, self._articleStopTimer, timer)
			else:
				self._articleStopTimer(timer)

	def _articleStopTimer(self, timer):
		try:
			timer.Stop()
		except Exception:
			log.debugWarning('UnigramPlus: reading timer cleanup failed', exc_info=True)

	def _observeReadingGesture(self, gesture):
		"""Observe user input; never consume or reroute it, even on failure."""
		try:
			if self._readingSession is not None:
				self._stopContinuousReading(fromInput=True)
				# Preserve only this Escape script's stop-without-leaving behavior.
				self._readingStoppedOnEscape = gesture if 'kb:escape' in gesture.normalizedIdentifiers else False
		except Exception:
			log.debugWarning('UnigramPlus: reading cancellation failed', exc_info=True)
		return True

	def readNextMessage(self, synth=None):
		# ВАЖНО: этот метод вызывается из фонового потока синтезатора (synthDoneSpeaking),
		# поэтому обращаться к UIA и посылать жесты прямо отсюда нельзя — это приводило
		# к зависаниям и гонкам. Переносим всю работу в поток событий NVDA.
		if not self.continuousChatReading or self._articleReading is not None:
			return
		queueHandler.queueFunction(queueHandler.eventQueue, self._readNextMessageNow, self._readingSession, synth)

	def _articleSpeak(self, state, obj):
		state['row'] = obj
		state['phase'] = 'speaking'
		state['paragraph'] = object()
		paragraph = state['paragraph']
		try:
			state['text'] = obj.name or ''
			cancelSpeech()
			if self._articleIsCurrent(state):
				speak([state['text'], CallbackCommand(
					lambda: self._articleSpeechDone(state, paragraph), name='Instant View paragraph end')])
		except Exception:
			if self._articleReading is state:
				self._stopContinuousReading()
			log.debugWarning('UnigramPlus: paragraph speech failed', exc_info=True)

	def _articleIsCurrent(self, state, row=None):
		if self._articleReading is not state:
			return False
		try:
			row = state['row'] if row is None else row
			focus = api.getFocusObject()
			if (self.continuousChatReading and self._readingSession is state['session']
				and not globalVars.appArgs.secure and not isRunningOnSecureDesktop()
				and synthDriverHandler.getSynth() is state['synth']
				and focus == row and focus.appModule is self
				and getInstantViewList(focus) == state['list']
				and (row != state['row'] or (focus.name or '') == state['text'])
				and self._articleReading is state and self._readingSession is state['session']):
				return True
		except Exception:
			pass
		if self._articleReading is state:
			self._stopContinuousReading()
		return False

	def _articleSpeechDone(self, state, paragraph):
		if not self.continuousChatReading or self._articleReading is not state or state['paragraph'] is not paragraph or state['phase'] != 'speaking':
			return
		if not self._articleIsCurrent(state):
			return
		state['phase'] = 'queued'
		try:
			queueHandler.queueFunction(queueHandler.eventQueue, self._articleAdvance, state, paragraph)
		except Exception:
			if self._articleReading is state:
				self._stopContinuousReading()

	def _articleAdvance(self, state, paragraph):
		if not self.continuousChatReading or self._articleReading is not state or state['paragraph'] is not paragraph or state['phase'] != 'queued':
			return
		if not self._articleIsCurrent(state):
			return
		state['phase'] = 'moving'
		try:
			# Waiting for focus is not speech completion. Do not cancel on old synth events.
			self._articleMoveTimer = core.callLater(2000, self._articleMovementTimedOut, state, paragraph)
			if self._articleIsCurrent(state):
				send('DownArrow')
		except Exception:
			if self._articleReading is state:
				self._stopContinuousReading()
			log.debugWarning('UnigramPlus: paragraph navigation failed', exc_info=True)

	def _articleMovementTimedOut(self, state, paragraph):
		if self._articleReading is state and state['paragraph'] is paragraph and state['phase'] == 'moving':
			self._stopContinuousReading()

	def _articleFocus(self, obj):
		state = self._articleReading
		if state is None or not self._articleIsCurrent(state, obj):
			return False
		if obj == state['row']:
			return True  # Duplicate event, not a new paragraph or an acknowledgement.
		if state['phase'] != 'moving':
			self._stopContinuousReading()
			return False
		timer = self._articleMoveTimer
		self._articleMoveTimer = None
		if timer is not None:
			self._articleStopTimer(timer)
		self._articleSpeak(state, obj)
		return self._articleReading is state

	def _isContinuousReadingFocus(self, obj):
		"""Preserve the original chat start targets, excluding editors."""
		try:
			if obj.appModule is not self or obj.role == Role.EDITABLETEXT:
				return False
			return UIAid(obj, 'Message_item') or UIAid(getattr(obj.parent, 'parent', None), 'Messages')
		except Exception:
			return False

	def _readNextMessageNow(self, session=None, synth=None):
		"""Выполняется уже в потоке событий NVDA."""
		if not self.continuousChatReading or session is None or session is not self._readingSession or self._articleReading is not None:
			return
		try:
			if synth is not None and synth is not synthDriverHandler.getSynth():
				return
			f = api.getFocusObject()
			if f.appModule is not self or f.role == Role.EDITABLETEXT or self.reachedEndOfChat:
				# значит мы не в окне юниграма или достигли конца чата
				self.continuousChatReading = False
				return
			# если больше сообщений нет, играем конец чата
			if UIAid(f, 'Message_item') and lastMessageInTheChat(f) or f.next and f.next.name == 'Ошибка в превью?' and f.next.role == Role.BUTTON:
				play('end of chat sound')
				# не делаем return, потому что вдруг неправильно функция lastMessageInTheChat сработала, и сообщения еще есть
			# устанавливаем флаг конца чата, если это не так, то он сбросится в гейнфокусе
			self.reachedEndOfChat = True
			send('DownArrow')
		except Exception:
			log.debugWarning("UnigramPlus: ошибка в readNextMessage", exc_info=True)
			self.continuousChatReading = False

	# Processing the message that got into focus
	def actionMessageFocusOld(self, obj):

		header = False
		admin_label = ""
		reactions = []
		profile_name = self.cache.get("profile name")
		# получаем тело и хвост оригинального сообщения
		d=cutMessage(obj.name)
		tail=d['tail']
		originalBody=d['body']

		# Убираем слово "Прочитано" в конце своих сообщений
		backupName = obj.name
		try:
			if tail.endswith(". Прочитано") and tail.startswith("Отправлено"):
				# тело и хвост пока не разделены, и возможно не надо будет разделять, в зависимости от флажка, поэтому меняем оба
				obj.name = obj.name[:-10]
				tail = tail[:-10]
		except: obj.name = backupName

		# убираем фразы "Получено во столько-то" и "Отправлено во столько-то" в конце сообщений
		backupName = obj.name
		try:
			if conf.get("sayMessageTail"):
				self.messageTailString = tail
				obj.name = originalBody
		except: obj.name = backupName

		if conf.get('messagesWithoutSmiles'):
			try:
				obj.name = cleanStringFromSmiles(obj.name)
			except: pass

		try:
			for item in obj.children:
				if UIAid(item, "Question"):
					# Processing messages containing a poll
					options, votes = "", ""
					for el in obj.children:
						if UIAid(el, "Votes"):
							votes = ". " + el.name + ". "
						elif el.role == Role.TOGGLEBUTTON and el.firstChild.role == Role.PROGRESSBAR:
							if el.childCount == 3:
								options += self.processingOfAnswerOptionsInSurveys(el)
							elif el.childCount == 2:
								options += el.children[1].name + ", "
					if options: options = _("Параметры ответа") + ": " + options
					obj.name = obj.name.replace(item.name + ", ", item.name + votes + options)
				elif item.role == Role.LINK and UIAid(item, 'Button') and conf.get("actionDescriptionForLinks"):
					# обработка предпросмотра ссылки
					description = ''
					if UIAid(item.firstChild, 'TitleLabel'):
						if item.name.startswith('Предпросмотр ссылки:'):
							description = item.name
						else:
							description = 'Предпросмотр ссылки: '
							i = item.firstChild
							while i is not None:
								if i.role == Role.STATICTEXT:
									description += ' ' + i.name
								i = i.next
					else:
						description=next((i.name for i in obj.children if i.name.startswith('Предпросмотр ссылки')), None)
					if description:
						obj.name=obj.name+'\n'+description
				elif UIAid(item, "Subtitle") and len(item.name) < 15 and " / " in item.name:
					# если в сообщении аудио и оно воспроизводится, в начале сказать текущее время воспроизведения
					obj.name = item.name + ", " + obj.name.replace(item.name[-5:], "")
				elif UIAid(item, "HeaderLabel"):
					header = item
		except: pass

		# Checking if a message is a call
		# непонятно какой тип сообщения имеется в виду, пока закомментирую
		# try:
			# if obj.firstChild.role == Role.LINK and not obj.firstChild.name and obj.childCount == 7 and UIAid(
					# obj.children[1], "TitleLabel") and obj.children[3].role == Role.STATICTEXT:
				# a = obj.children[1].name
				# b = ",".join(obj.children[3].name.split(",")[1:])
				# obj.name = obj.name.replace(a, a + b)
		# except: pass

		# Checking Whether to Add a Message Sender Name
		# имя собеседника нужно добавлять только в личных чатах, поэтому добавляю эту проверку
		chatIsPrivate = None
		try:
			cAI = profile_name.children[1].name
			chatIsPrivate = cAI.startswith("был(а) ") or cAI.startswith("в сети") or cAI.startswith("last seen")
		except: pass
		sender = ""
		if conf.get("saySenderName") in ("sent", "all") and tail.startswith(_tr('Отправлено')) and not header:
			sender = _("Вы") + ". \r\n"
		elif chatIsPrivate and conf.get("saySenderName") in ("received", "all") and profile_name and not UIAid(
				obj.simpleFirstChild, "Photo", "HeaderLabel") and obj.simpleFirstChild.location.left - obj.location.left < 30 and not header:
			sender = profile_name.firstChild.name + ". \r\n"
		# Check the status of the message, whether it is read and sent
		# смысл непонятен, возможно устарел, пока закомментирую
		# Checking only sent messages
		# if obj.name.endswith(". "):
			# if sender_message == "send":
				# obj.name = _("Не отправлено") + ". " + obj.name
		# else:
			# if keywords[0] in self.end_text:
				# If the message is read, delete information about it
				# obj.name = obj.name.replace(keywords[0], ".", -1)
			# elif keywords[1] in self.end_text:
				# If the message is not read, check whether it is necessary to display information about it
				# if (sender_message == "received") or (profile_name and profile_name.childCount == 1):
					# obj.name = obj.name.replace(keywords[1], ".", -1)
		obj.name = sender + obj.name
		# костыль
		# если это пересланная в основную ленту История, формируем имя для озвучки, потому что по умолчанию его нет
		backupName=obj.name
		try:
			if not any (i in obj.name for i in ('\r\n', '\n\n')) and (obj.name.startswith(', Получено в ') 
					or obj.name.startswith('Получено в ') and obj.name[13]==':' and obj.name[11:13].isdigit() and obj.name[14:16].isdigit()):
				formingName=''
				# сначала проверяем есть ли видео
				t=next((True for i in obj.children if UIAid(i, 'Overlay')), None)
				if t:
					formingName='Видео. '
				# теперь проверяем есть ли текст в детях
				for i in obj.children:
					if UIAid(i, 'TextBlock'):
						formingName=formingName+'\n'+i.name
				if formingName:
					obj.name = formingName+'\r\n , '+obj.name
		except: backupName=obj.name

		# коррекция пересылки от себя
		backupName = obj.name
		try:
			l = obj.name.splitlines(True)
			if len(l) > 1 and l[1][:-4] == ". Пересылка от " + l[0][:-2]:
				obj.name = str(l[0][:-2]) + ". \r\nПересылка. \r\n"
				for i in l[2:]:
					obj.name += str(i)
		except: obj.name = backupName

		# получаем имя канала или чата, отрезая количество подписчиков или участников. Пригодится для разных штук ниже.
		try:
			titleName = ")(_-!;.,+ зАглушка)"
			if profile_name and profile_name.location.width != 0:
				titleName = profile_name.firstChild.name
				if not titleName: titleName = ")(_-!;.,+ зАглушка)"
		except:
			titleName = ")(_-!;.,+ зАглушка)"

		# сигнализировать, если в сообщении есть ссылка
		try:
			if conf.get("beepOnMessagesWithLink"):
				hasLink = False
				for c in obj.children:
					for i in c.children:
						if (i.role == Role.LINK
								and not (i.name == i.parent.name and i.parent.role == Role.STATICTEXT)
								and not i.name.startswith("@")
								and not UIAid(i, "Button", "Overlay", "Reply")
								and not "ПОДПИСАТЬСЯ" in i.name.upper()
								and not "ПОДПИШИСЬ" in i.name.upper()
								and not "ПОДПИШИТЕСЬ" in i.name.upper()
								and not "ПОДПИСЫВАЙТЕСЬ" in i.name.upper()
								and not "ПРЕДЛОЖИТЬ НОВОСТЬ" in i.name.upper()
								and not "Пересылка от " + i.name in obj.name
								and (i.name and not i.name[:-1].upper() in titleName.upper())
								and not titleName[:-1].upper().replace(" ", "") in i.name.upper().replace(" ", "")
								and not obj.name.startswith(i.name)
								and not i.name.startswith("#")
						):
							# message(i.name)
							hasLink = True
							break  # выход из вложенного for
					if hasLink: break  # выход из внешнего for
				if hasLink:
					bp('link')
		except: pass

		# озвучка текста при нескольких прикрепленных файлах
		backupName = obj.name
		try:
			textMessage = next((item.name[:-2] for item in obj.children if
								UIAid(item, "TextBlock", 'Message_item', "Message", "Question")), None)
			if textMessage:
				if textMessage.startswith('Фотография, '):
					textMessage = textMessage[12:]
				elif textMessage.startswith('Видео, '):
					textMessage = textMessage[7:]
				textMessage = textMessage.replace("\u200d\r", "")
				for i in range(len(textMessage)):
					if textMessage[i].isalpha(): break
				for j in range(i + 1, len(textMessage)):
					if not textMessage[j].isalpha(): break
				if not (textMessage[i:j] in obj.name):
					obj.name += ". " + textMessage
		except: obj.name = backupName

		# Отрезание слова "сообщение"  в голосовом сообщении
		# и переставление слова "Голосовое" в начало сообщения, по флажку
		backupName = obj.name
		try:
			shft = conf.get("voiceMessageFirst")
			if "\r\n. Голосовое сообщение, " in obj.name:
				if shft:
					obj.name = "Голосовое.\r\n" + obj.name.replace("\r\n. Голосовое сообщение, ", "\r\n. ", 1)
				else:
					obj.name = obj.name.replace("\r\n. Голосовое сообщение, ", "\r\n. Голосовое, ", 1)
			elif ". \r\nГолосовое сообщение, " in obj.name:
				if shft:
					obj.name = "Голосовое.\r\n" + obj.name.replace(". \r\nГолосовое сообщение, ", ". \r\n ", 1)
				else:
					obj.name = obj.name.replace(". \r\nГолосовое сообщение, ", ". \r\nГолосовое, ", 1)
			elif obj.name.startswith("Голосовое сообщение"):
				obj.name = obj.name.replace(" сообщение", "", 1)
			elif obj.name.startswith("Вы.\nГолосовое сообщение, "):
				obj.name = obj.name.replace("Вы.\nГолосовое сообщение, ", "Вы.\nГолосовое, ", 1)
		except:
			obj.name = backupName

		# отрезания слов Админ и Владелец, если не отмечен соответствующий флажок в настройках
		try:
			backupName = obj.name
			if not conf.get("notify administrators in messages"):
				l = obj.name.split('\r\n')
				if len(l) > 2:
					i = 2 if l[0] == 'Голосовое.' else 1
					if l[i].startswith(', '):
						# удаляем поле "админ"
						obj.name = obj.name.replace(l[i] + '\r\n', '', 1)
		except:
			obj.name = backupName
		# отрезаем смайлики из заголовка
		try:
			backupName=obj.name
			if conf.get('headersWithoutSmiles'):
				i=obj.name.rfind('\r\n')
				if i != -1:
					obj.name = cleanStringFromSmiles(obj.name[:i])+obj.name[i:]
		except:
			obj.name=backupName

		# Отрезаем слово Изменено, если не отмечен флажок в настройках
		try:
			backupName = obj.name
			if not conf.get("sayMessageWasChanged"):
				t = next((i for i in obj.children if UIAid(i, 'Label')), None)
				if t and 'изменено' in t.name:
					l = obj.name.rsplit(', изменено', 1)
					obj.name = ''.join(l)
		except:
			obj.name = backupName

		# добавляем в имя точку и пробел, чтобы была пауза
		backupName = obj.name
		try:
			if not conf.get('messageHeaderAtTheEnd'):
				l = obj.name.split('\r\n')
				if len(l) > 1:
					namePosition = 1 if obj.name.startswith("Голосовое.\r\n") else 0
					e = l[namePosition][-1]
					if e.isalpha() or e.isdigit():
						# obj.name=obj.name.replace('\r\n', '. \r\n', namePosition)
						obj.name = obj.name.replace(l[namePosition], l[namePosition] + '. ', 1)
		except:
			obj.name = backupName

		# Отрезание лишней точки с пробелом, которую юниграм почему-то иногда вставляет в начало текста сообщения, и тогда она озвучивается синтезатором почем зря.
		# Это точно не вызвано предыдущим блоком добавления  точки с пробелом после имени, как можно заподозрить. Проверено без дополнениЯ, это делает сам юниграм.
		try:
			backupName = obj.name
			if '\r\n. ' in obj.name:
				t = next((i for i in obj.children if UIAid(i, 'TextBlock')), None)
				if not t or not t.name.startswith('. '):
					obj.name = obj.name.replace('\r\n. ', '\r\n', 1)
		except:
			obj.name = backupName

		# Отрезаем точку, которую юниграм добавляет в поле "ответ для" и "пересылка", если перед этой точкой не буква или цифра, потому что тогда она озвучивается синтезатором почем зря
		try:
			backupName = obj.name
			first = obj.name.find('\r\n')
			second = obj.name.find('\r\n', first + 1)
			if obj.name[second - 2:second] == '. ' and not (
					obj.name[second - 3].isalpha() or obj.name[second - 3].isdigit()):
				obj.name = obj.name[:second - 2] + obj.name[second:]
		except:
			obj.name = backupName

		# Переставляем слово "Отправка" в начало сообщения, если оно еще не успело отправиться
		backupName = obj.name
		try:
			# ловить по кнопке "Отмена загрузки" в детях не получается, потому что ее нет при долгой загрузке текстовых сообщений
			# t=next((i for i in obj.children if i.name=='Отмена загрузки' and UIAid(i, 'Button')), None)
			if obj.name.endswith(', Отправка'):
				obj.name = 'Отправка, ' + obj.name[:-10]
			else:
				# при отправке в канал в конце еще добавляется количество просмотров
				l = obj.name.rsplit(', Отправка. ', 1)
				if len(l) > 1 and 'просмотр' in l[1]:
					obj.name = 'Отправка, ' + l[0] + '. ' + l[1]
		except:
			obj.name = backupName

		# обработка озвучивания пересланного контакта
		backupName = obj.name
		try:
			if obj.name.endswith('\r\nКонтакт'):
				pr = t = s = b = None
				for i in obj.children:
					if UIAid(i, 'PhotoRoot'):
						pr = True
					elif UIAid(i, 'Title'):
						t = i.name
					elif UIAid(i, 'Subtitle'):
						s = i.name
					elif UIAid(i, 'Button') and i.name == 'ПОДРОБНЕЕ':
						b = True
					if pr and t and s and b:
						break
				if pr and t and s and b:
					obj.name = obj.name + '\r\n' + t + '\r\n' + s
		except:
			obj.name = backupName

		# когда отвечаешь на сообщение в комментариях к посту в канале, то не озвучивается, что это ответ. Исправляю.
		# заодно добавляем озвучку Ответ для в сообщениях, отправленных через функцию Ответить в другом чате
		backupName = obj.name
		try:
			if not '\r\nОтвет для ' in obj.name:
				r = next((i.name for i in obj.children if UIAid(i, 'Reply')), None)
				if r:
					replyName = ''
					if r.startswith('  '):
						replyName = r.split(':')[0]
					else:
						s = '    '  # при ответе на сообщение в комментариях к посту канала в в поле Reply есть такая подстрока – там специфические пробелы и спецсимвол
						if s in r:
							replyName = r.split(s)[0]
					if replyName:
						i = obj.name.rfind('\r\n')
						if i == -1:
							obj.name = 'Ответ для ' + replyName + '. \r\n' + obj.name
						else:
							obj.name = obj.name[:i + 2] + 'Ответ для ' + replyName + '. \r\n' + obj.name[i + 2:]
		except:
			obj.name = backupName

		# переставляем фразу "Не прочитано" в собственном сообщении из конца в начало
		backupName = obj.name
		try:
			if obj.name.endswith(". Не прочитано") and obj.name.startswith("Вы.\n"):
				obj.name = "Не прочитано. " + obj.name[:-13]
		except:
			obj.name = backupName

		if conf.get('beepOnReactions'):
			if "реакци" in self.messageTailString:
				bp('reactions')

		backupName = obj.name
		try:
			# перенос заголовка в конец сообщения
			if conf.get('messageHeaderAtTheEnd'):
				i = obj.name.rfind('\r\n')
				if i != -1:
					self.messageTailString = obj.name[:i] + ', ' + self.messageTailString
					obj.name = obj.name[i + 2:] + '\r\n' + obj.name[:i]
				# else:
				elif UIAid(obj.parent.next, 'VerticalScrollBar'):
						# возможно это сообщение в профиле чата в списке файлов, медиа и т.д., тогда там так
						t=next((i.name for i in obj.children if UIAid(i, 'Title')), None)
						if not t or not t in obj.name:
							t=': '
						i=obj.name.find(t)
						if i != -1:
							if t==': ':
								i+=2
							obj.name = obj.name[i:]+' : '+obj.name[:i]
							if obj.name.endswith(': '):
								obj.name=obj.name[: -2]
		except:
			obj.name = backupName


		backupName = obj.name
		try:
			# выделеное сообщение помечаем в начале
			if State.SELECTED in obj.states:
				obj.name = "выбрано" + ". " + obj.name
		except:
			obj.name = backupName
		# конец костыля
		return obj.name

	def actionMessageFocusEx(self, obj) -> str:
		pass

	actionMessageFocus = actionMessageFocusOld

	# формирование имени чата в списке чатов
	def actionChatElementInFocus(self, obj):
		backupName = obj.name
		try:
			# удаляем слово Закреплён для закрепленных чатов
			obj.name=obj.name.replace(_tr(', Закреплён, '), ', ',1)
			# если это секретный чат, вырезаем пометку в начале, чтобы дальнейшая обработка прошла единообразно, а в после обработки вернем
			secretChatFlag = obj.name.startswith('Секретный чат. ')
			if secretChatFlag:
				obj.name = obj.name[15:]
			# получаем имя чата
			chatTitle = next(i.name for i in obj.children if UIAid(i, "TitleLabel"))
			# получаем тип чата
			chatType = obj.name.split(", ")[0] if not obj.name.startswith(chatTitle) else None
			# формируем строку чата в списке чатов
			chatString = chatAliases.get(chatTitle)
			# получаем список подстрок базовой строки и начальный индекс обхода в нём
			tmpString = obj.name.replace(chatTitle, "заглушка",
										 1)  # заглушка нужна на случай, если в имени чата есть запятые, тогда сплит ниже будет некорректный
			objNameSplit = tmpString.split(", ")
			i = 2 if chatType else 1
			# добавляем верифицированный аккаунт
			if i < len(objNameSplit) and objNameSplit[i] == "Верифицированный аккаунт":
				if conf.get("sayVerified"):
					chatString = chatString + ", Верифицированный"
				i += 1
			# обрабатываем premium аккаунт
			if i < len(objNameSplit) and objNameSplit[i] == "Premium-аккаунт":
				i += 1
				if conf.get("sayPremiumInChatList"):
					chatString = chatString + ", Premium-аккаунт"
			# обрабатываем добавление типа чата
			if chatType and conf.get("voiceTypeAfterChatName") == "afterName":
				chatString = chatString + ", " + chatType
			elif chatType and conf.get("voiceTypeAfterChatName") == "beforeName":
				chatString = chatType + ", " + chatString
			# обработка признака "в сети"
			if i < len(objNameSplit) and objNameSplit[i] == "в сети":
				chatString = chatString + ", в сети"
				i += 1
			# обрабатываем число новых сообщений
			lengthNew = 0
			if i < len(objNameSplit) and reNewMessagesInChatLst.match(objNameSplit[i]):
				# убираем разделитель тысяч из числа, чтобы нормально озвучивалось
				nI = objNameSplit[i].find(" н")
				s1 = reNonDigit.sub('', objNameSplit[i][:nI])
				s2 = objNameSplit[i][nI:].rsplit(maxsplit=1)[0]  # заодно убираем слово "сообщений"
				if conf.get("newMessagesBeforeChatName"):
					chatString = s1 + s2 + ', ' + chatString
					# запоминаем длину подстроки новых, чтобы знать куда вставить подстроку числа упоминаний в следующем блоке
					lengthNew = len(s1 + s2 + ', ')
				else:
					chatString = chatString + ", " + s1 + " " + s2
				i += 1
			# обрабатываем число упоминаний
			if i < len(objNameSplit) and reMentionsInChatList.match(objNameSplit[i]):
				# убираем разделитель тысяч из числа, чтобы нормально озвучивалось
				nI = objNameSplit[i].find(" у")
				s1 = reNonDigit.sub('', objNameSplit[i][:nI])
				if conf.get("mentionsBeforeChatName"):
					chatString = chatString[:lengthNew] + s1 + " вам" + ', ' + chatString[lengthNew:]
				else:
					chatString = chatString + ", " + s1 + " вам"
				i += 1
			# обрабатываем "новая реакция"
			if i < len(objNameSplit) and objNameSplit[i] == "Новая реакция":
				if conf.get("sayNewReaction"):
					chatString = chatString + ", Новая реакция"
				i += 1
			# обрабатываем "Без уведомлений"
			if i < len(objNameSplit) and objNameSplit[i] == "Без уведомлений":
				i += 1
				if conf.get("sayMutedInChatList"):
					chatString = chatString + ", Без уведомлений"
			# обрабатываем текст и время последнего сообщения
			if objNameSplit[i] == 'Голосовое сообщение':
				objNameSplit[i]='Голосовое'
			elif objNameSplit[i].endswith(': Голосовое сообщение'):
				objNameSplit[i] = objNameSplit[i][:-21]+': Голосовое'
			if conf.get('messagesWithoutSmiles'):
				for j in range(i, len(objNameSplit)-1):
					objNameSplit[j]=cleanStringFromSmiles(objNameSplit[j])
			elif conf.get('headersWithoutSmiles'):
				s=objNameSplit[i]
				j=s.find(': ')
				if j != -1:
					objNameSplit[i]=cleanStringFromSmiles(s[:j])+s[j:]
			if conf.get("sayMessageTail"):
				self.messageTailString = objNameSplit.pop(-1)
			for j in range(i, len(objNameSplit)):
				chatString = chatString + ", " + objNameSplit[j]
			# записываем сформированную строку для показа
			obj.name = chatString
			# возвращаем признак "Секретный чат", если он есть
			if secretChatFlag:
				obj.name = 'Секретный чат. ' + obj.name
			# выравниваем поведение выбрано-не выбрано в списке чатов, а то оно там инверсное, и заодно переставляем слово "Выбрано" в начало
			if State.SELECTED in obj.states:
				obj.name = "выбрано. " + obj.name
			else:
				obj.states.add(State.SELECTED)
		except:
			obj.name = backupName
		return obj.name

	def activateOptionForMenu(self, option, listName=False):
		self.continuousChatReading=False
		if self.menuChoiceName: return False
		obj = api.getFocusObject()
		# если фокус в списке тем, то выходить точно не нужно, обходим следующие проверки
		# сделал обход проверок для выхода таким костылем, потому что некогда разбираться зачем нужны эти проверки, потом разберусь
		try:
			t = obj.parent.UIAAutomationId=='ScrollingHost' and  obj.parent.previous.previous.previous.UIAAutomationId=='Profile'
		except: t=False
		# еще обходим следующие проверки, если фокус в списке файлов и т.п. в профиле  чата
		try:
			tt = UIAid(obj.parent.parent.firstChild.next.next, 'Title') and UIAid(obj.parent.next, 'VerticalScrollBar')
		except: tt=False
		if not t and not tt:
			try:
				if listName == "Messages" and not (UIAid(obj, 'Message_item') or UIAid(obj.parent, 'Message_item') or UIAid(obj.parent.parent, 'Message_item')):
					return False
				elif listName == "ChatsList" and hasattr(obj.parent,'UIAAutomationId') and obj.parent.UIAAutomationId and obj.parent.UIAAutomationId != listName and not UIAid(obj.parent, 'ChatFolders', 'ChatFoldersSide'):
					return False
				elif not listName and (not UIAid(obj, "Message_item") and not UIAid(obj.parent, "ChatsList")):
					return
			except:
				return False
		self.menuChoiceName = option
		send('Applications')

	def getMessagesElement(self):
		obj = self.cache.get("messages")
		if not obj or not obj.location or not obj.location.width:
			obj=next((i for i in getElements() if UIAid(i, "Messages")), None)
			if obj:
				self.cache.save("messages", obj)
		return obj

	def processingOfAnswerOptionsInSurveys(self, obj):
		tmp_el = obj.firstChild
		processing_of_answer_options_in_surveys = False # Checking the correctness of the answer in the vote
		while tmp_el.next: # Going through the elements, checking if this option is the correct answer in the vote
			tmp_el = tmp_el.next
			if tmp_el.name == "\uf13e": processing_of_answer_options_in_surveys = True
		# _("Right answer") # This is necessary for this phrase to appear in the translation dictionary
		_("Правильный ответ") # This is necessary for this phrase to appear in the translation dictionary
		# return f'{_("Right answer")+": " if processing_of_answer_options_in_surveys else ""}{obj.name}, '
		return f'{_("Правильный ответ")+": " if processing_of_answer_options_in_surveys else ""}{obj.name}, '

	# A timer that checks if the voice message has been converted to text
	def waitingForRecognition(self, obj):
		# ожидание преобразования голосового в текст: тики через core.callLater (главный поток NVDA),
		# лимит попыток (около 60 с) и отмена через токен, который сбрасывается в AppModule.terminate()
		interval = 500
		maxAttempts = 120
		self._recognitionToken = getattr(self, '_recognitionToken', 0) + 1
		token = self._recognitionToken
		def tick(obj, attempt):
			if token != getattr(self, '_recognitionToken', 0) or attempt > maxAttempts: return
			try:
				nxt = obj.next if obj else None
				if not nxt: return
				if UIAid(nxt, "RecognizedText") and nxt.name:
					text = nxt.name
					try: playWaveFile(baseDir+"RecognitionFinish.wav")
					except: pass
					core.callLater(400, message, text)
					return
			except Exception:
				log.debugWarning("UnigramPlus: ошибка в waitingForRecognition", exc_info=True)
				return
			core.callLater(interval, tick, obj, attempt + 1)
		core.callLater(interval, tick, obj, 1)

	def event_gainFocus(self, obj: NVDAObject, nextHandler):
		"""Код этой функции отрабатывает только один раз при старте плагина,
		после чего ссылке event_gainFocus присваивается значение event_gainFocusMain,
		и соответственно все вызовы event_gainFocus приводят к вызову функции event_gainFocusMain"""

		# если уид  у obj — RootWebArea, значит это не первый запуск, а, например, открылся видеоплеер, и тогда создается  новый instance класса и запускается "родной" event_gainFocus, поэтому делаем такую проверку
		if UIAid(obj, 'RootWebArea'):
			cancelSpeech()
		else:
			# при новом старте юниграма очищаем кэш дополнения
			self.cache._items={}
			# проверяем текущий язык интерфейса, и выполняем соответствующую инициализацию
			o=next((t for t in getElements() if UIAid(t, "SearchField")), None)
			if o is not None:
				_tr.setLangByPhrase(o.name)
			# если ничего не вышло, устанавливаем русский, хотя он итак русский по умолчанию
			else: _tr.setLangMap('ru')
			# при первом старте открываем папку по умолчанию
			try:
				i=conf.get("defaultChatFolderIndex")
				if i:
					cancelSpeech()
					o=next((t for t in getElements() if UIAid(t, 'ChatFolders', 'ChatFoldersSide')), None)
					if i>=o.childCount:
						# значит количество папок уменьшилось и номер папки по умолчанию больше количества папок
						i=0
						conf.set("defaultChatFolderIndex", 0)
					o.children[i].setFocus()
					send("enter")
					cancelSpeech()
				sleep(0.3)
				# self.script_toChatList(None)
			except:
				# Если папок нет, то попадем сюда, ставим фокус в список чатов
				self.script_toChatList(None)

		# переназначаем указатель на обработчик события на нашу основную функцию
		self.event_gainFocus = self.event_gainFocusMain
		# и вызываем её первый раз вручную явно
		# self.event_gainFocusMain(obj, nextHandler)
		# ставим фокус в список чатов
		self.script_toChatList(None)

	def event_gainFocusMain(self, obj: NVDAObject, nextHandler):
		"""Основной код обработки события gainFocus"""
		if self._articleFocus(obj):
			# Preserve NVDAObject.event_gainFocus's non-speech notifications.
			braille.handler.handleGainFocus(obj)
			braille.input.handler.handleGainFocus(obj)
			vision.handler.handleGainFocus(obj)
			return
		global lastMessageFocus, muteMessage, chatWasJustEntered, chatToSetFocus, messageWasJustForwarded, forwardingCanceled, accountWasJustSwitched
		if self.isSkipName:
			cancelSpeech()
			self.isSkipName -= 1
		if self.scrollMessages:
			# нажат жест для перехода к ближайшей кнопке даты или кнопке "Непрочитанные сообщения" в чате
			if (
					obj.role==Role.BUTTON and (
						obj.name in (unreadMessagesButtonName, _tr('Непрочитанные сообщения'))
						or obj.name == _tr('Сегодня')
						or isDateLabel(obj.name)
					)
			):
				# в фокусе кнопка даты
				self.scrollMessages=False
				message(obj.name)
			else:
				# отключаем имя сообщения, чтобы не озвучивалось промежуточное, пока идёт перебор
				obj.name=''
				# ставим временную метку, чтобы остановить по паузе в скрипте, если кнопка с датой не нашлась
				self.timeStamp=time.time()
				# посылаем очередную стрелку вверх или вниз
				send(self.passDirection)
				beep(77,20)
			return
		if self.continuousChatReading:
			# Legacy chat acknowledgement; Instant View has its own owned speech callback.
			self.reachedEndOfChat=False
			if conf.get('soundAtContinuousReading'):
				play('nextMessage.wav')
		if UIAid(obj, 'RootWebArea') and obj.role==Role.DOCUMENT:
			# при открытии видеоплеера фокус падает куда-то не туда, делаем таб, чтобы поставить в окно плеера и сразу были доступны кнопки управления
			cancelSpeech()	
			send('Tab')
			return
		# после перехода к последнему сообщению в чате по Alt+2, когда нажимается кнопка "Перейти в конец", фокус иногда улетает в поле редактирования. Возвращаем на последнее сообщение.
		if self.goToEndButtonWasJustPressed:
			self.goToEndButtonWasJustPressed=False
			# похоже, после нажатия кнопки Перейти в конец фокус в юниграме всегда сначала падает в поле редактирования, 
			# а потом его юниграм сам возвращает на сообщение, но не всегда успешно.
			# Поэтому делаем паузу, чтобы дать возможность юниграму самому разобраться, а если фокус остался останется в поле редактирования, тогда возвращаем принудительно
			sleep(0.1)
			if UIAid(obj, 'TextField'):
				m=self.getMessagesElement()
				if m and m.lastChild:
					# вообще-то, раз была кнопка Перейти в конец, то список сообщений есть и не пустой, но для перестраховки делаю эту проверку
					m.lastChild.setFocus()
					send('End')
				return
		# после пересылки из чата фокус улетает в поле ввода сообщения, возвращаем на сообщение, которое пересылали
		if messageWasJustForwarded or forwardingCanceled:
			if UIAid(obj, 'SearchField') or obj.role==Role.LISTITEM and UIAid(obj.parent, 'ForumList'):
				# значит пересылка в чат с темами
				if UIAid(obj, 'SearchField'):
					# иногда в этом случае фокус падает не в список тем, а в поле поиска, ставим его в список тем
					t=next((i for i in getElements() if i.role==Role.DIALOG and i.name in ('Всплывающее окно', 'Popup')), None)
					tt=None
					if t:
						tt=next((i.firstChild for i in t.children if UIAid(i, 'ForumList')), None)
					if tt:
						tt.setFocus()
			else:
				if lastMessageFocus:
					if conf.get('soundOnForwarding'):
						muteMessage=True
					lastMessageFocus.setFocus()
					lastMessageFocus=None
					if conf.get('soundOnForwarding'):
						if messageWasJustForwarded:
							play('forwarding.wav')
						elif forwardingCanceled:
							play('cancelForwarding.wav')
			messageWasJustForwarded=False
			forwardingCanceled=False
			return
		if muteMessage:
			cancelSpeech()
			muteMessage=False
			if self.sayNeprochitannye:
				# иногда кнопка Непрочитанные при входе в чат не озвучивается при постановке через setFocus, поэтому озвучиваем таким костылем
				self.sayNeprochitannye=False
				message(unreadMessagesButtonName)
				if conf.get('focusOnChatEntering')=='firstUnreadMessage':
					# sleep(0.023*len(unreadMessagesButtonName))
					sleep(0.12)
					send('downArrow')
			return
		if UIAid(obj, 'RootWebArea') and lastMessageFocus:
			muteMessage=True
			# message(_tr('Выключить звук'), speechPriority=Spri.NOW)
			t=searchTree(lastMessageFocus.parent.parent.parent, uid='VolumeButton')
			if t:
				cancelSpeech()
				t.setFocus()
				lastMessageFocus=None
			return
		# обход ссылки Icon с логотипом юниграм, которая ничего не делает
		try:
			if UIAid(obj, 'Icon') and obj.role==Role.LINK and isUnigramWindowAbove(obj, 2):
				self.sendLastTabDirection()
		except: pass
		# обход Истории при движении табом, если отмечен соответствующий флажок
		try:
			if conf.get("hideStories"):
				if obj.name=='Установить эмодзи-статус' and UIAid(obj, 'Icon') or obj.name=='Моя история' and UIAid(obj.firstChild, 'Initials') or  obj.name.startswith("История от ") and obj.name[11:].startswith(obj.lastChild.name) or obj.name==obj.lastChild.name=='Моя история':
					self.sendLastTabDirection()
					cancelSpeech()
					return
		except: pass
		if conf.get('hideElementsAccessibleByGestures'):
			# обход элементов интерфейса, доступных по жестам
			if (
				# Меню навигации
				UIAid(obj, 'Photo') and obj.name=='Открыть меню навигации' 
				# Новая беседа
				or obj.name=='Новая беседа' and UIAid(obj, 'ComposeButton')
				# Настройки прокси
				or UIAid(obj, 'Proxy') and obj.name=='Настройки прокси'
				# Дополнительные параметры
				or UIAid(obj, 'HeaderMore', "Options", "Menu", "Settings") and obj.role == Role.BUTTON 
				# кнопка Поиск
				or UIAid(obj,'SearchOption') and obj.next and UIAid(obj.next, 'HeaderMore') and obj.role==Role.BUTTON 
				# Войти в видеочат
				or UIAid(obj,'Call') and obj.next and UIAid(obj.next, 'SearchOption') and obj.role==Role.BUTTON 
				# кнопка Видеозвонок в личном чате
				or UIAid(obj, 'VideoCall') and obj.role==Role.BUTTON
				# кнопка Прикрепить медиа
				or UIAid(obj, 'ButtonAttach')
				# кнопка Эмодзи
				or UIAid(obj, 'ButtonStickers')
				# Кнопка Записать голосовое сообщение
				or UIAid(obj, 'btnVoiceMessage') and not self.voiceToVideoRecordingModeWasJustSwitched
				# Кнопка профиля в открытом чате
				or UIAid(obj, 'Profile') and obj.previous and obj.previous.name=='Фотография профиля' and obj.role==Role.BUTTON
				# Фотография профиля в открытом чате. Ее можно открыть, войдя в профиль, поэтому здесь можно скрыть
				or obj.name=='Фотография профиля' and obj.next and UIAid(obj.next, 'Icon', 'Profile')
				# Кнопка Назад при открытом чате
				or UIAid(obj, 'BackButton') and obj.next and obj.next.name=='Фотография профиля'
				):
				self.sendLastTabDirection()
				cancelSpeech()
				return
			# Обход поля поиска и панели папок при движении табом, тут нужно убирать фокус, только если последнее нажатие было таб, а не специальный жест, поэтому обрабатываем отдельно
			if self.tabWasJustPressed:
				self.tabWasJustPressed=False
				if (UIAid(obj, 'SearchField') and obj.next and obj.next.name=='Новая беседа'
				or UIAid(obj.parent, 'ChatFolders') and obj.parent.parent.role!=Role.DIALOG):
					cancelSpeech()
					self.sendLastTabDirection()
					return
		# если было переключение режима записи голоса и видео, то не делаем обход кнопки выше, и здесь сбрасываем флаг
		if self.voiceToVideoRecordingModeWasJustSwitched:
			self.voiceToVideoRecordingModeWasJustSwitched=False
		try:
			if self.upArrowOnEnteringChatWasSent:
				# продолжаем поиск кнопки Непрочитанные
				self.upArrowOnEnteringChatWasSent=False
				if obj.name in ('Непрочитанные сообщения', unreadMessagesButtonName):
					message(unreadMessagesButtonName)
					if conf.get('focusOnChatEntering')=='firstUnreadMessage':
						# sleep(0.023*len(unreadMessagesButtonName))
						sleep(0.12)
						send('downArrow')
					return
				else:
					# предыдущий элемент - не кнопка Непрочитанные, поэтому возвращаемся на место
					self.backOnPlace=True
					self.isSkipName=1
					send('downArrow')
					return
			if self.backOnPlace:
				# значит мы в процессе поиска кнопки Непрочитанные и вернулись сверху назад. И инициируем проверку следующего элемента
				self.backOnPlace=False
				self.downArrowOnEnteringChatWasSent=True
				self.isSkipName=1
				send('downArrow')
				return
			if self.downArrowOnEnteringChatWasSent:
				# продолжаем поиск кнопки Непрочитанные в следующем элементе
				self.downArrowOnEnteringChatWasSent=False
				if obj.name in ('Непрочитанные сообщения', unreadMessagesButtonName):
					message(unreadMessagesButtonName)
					if conf.get('focusOnChatEntering')=='firstUnreadMessage':
						# sleep(0.023*len(unreadMessagesButtonName))
						sleep(0.12)
						send('downArrow')
					return
				else:
					# среди соседних элементах кнопки Непрочитанные нет, ищем ее с нуля
					m=next((i for i in getElements() if UIAid(i, 'Messages')), None)
					if m:
						t=next((i for i in m.children if i.name in ('Непрочитанные сообщения', unreadMessagesButtonName)), None)
						if t:
							self.sayNeprochitannye=True
							muteMessage=True
							t.firstChild.setFocus()
							return
					# даже если кнопка Непрочитанные не нашлась, после стрелки вниз остаёмся на месте, потому что это могло быть последнее сообщение в чате, и подниматься от него не нужно

			if chatWasJustEntered: 
				chatWasJustEntered=False
				if UIAid(obj, 'BackButton'):
			# делаем, чтобы при открытии чата с темами фокус сразу падал на список тем
					cancelSpeech()
					t=next((i for i in getElements() if UIAid(i, 'ScrollingHost') and hasattr(i, 'next') and UIAid(i.next, 'ChatsList')), None)
					sleep(0.2)
					play("EnteringTopicList.wav")
					sleep(0.2)
					t.children[0].setFocus()
					return
				if conf.get('focusOnChatEntering') != 'unigramDefault' and self.chatHasUnreadMessages and obj.name not in ('Непрочитанные сообщения', unreadMessagesButtonName):
					self.chatHasUnreadMessages =False
					# инициируем поиск кнопки Непрочитанные, отправляем стрелку вверх
					self.upArrowOnEnteringChatWasSent=True
					self.isSkipName=1
					send('upArrow')
					return
		except: pass
		# при пересылке в чат с темами ставим фокус на список тем
		try:
			if UIAid(obj, 'SearchField'):
				t=None
				i= obj.next
				while i:
					if UIAid(i, 'ForumList') and i.firstChild:
						t=i.firstChild
						break
					i=i.next
				if t:
					t.setFocus()
		except: pass
		try:
			# начиная с версии 12.10 при пересылке в чат с темами фокус падает на кнопку "Назад", а не в поиск
			if UIAid(obj, 'BackButton') and UIAid(obj.next.next.next, 'ForumList'):
				obj.next.next.next.firstChild.setFocus()
		except: pass
		# иногда фокус падает в мёртвую зону, которая является корневым окном Unigram. Тогда уводим фокус на первый чат в списке чатов
		try:
			if obj.name=='Unigram' and obj.role==Role.WINDOW:
				self.script_toChatList(None)
		except: pass
		# Если вызвано контекстное меню и в фокусе пункт "Изменено", ставим фокус на следующий пункт
		try:
			if self.applicationsKeyPressed and obj.firstChild.name  in (menuIcons['reply'], menuIcons['ishodnoe'], menuIcons['changedMessage']):
				self.applicationsKeyPressed  = False
				obj.next.setFocus()
				nextHandler()
				return
		except Exception:
			pass
		#####
		if conf.get("automatically announce new messages") and Chat_update.pouse:
			# Since the timer is suspended when the program window is minimized, it needs to be restored as soon as the focus is set on some element in the window
			Chat_update.restore(self)
		if conf.get("automatically announce activity in chats") and Title_change_tracking.pouse:
			# Since the timer is suspended when the program window is minimized, it needs to be restored as soon as the focus is set on some element in the window
			Title_change_tracking.restore(self.cache)
		if self.isOpenProfile:
			self.isOpenProfile = False
			panel = next((item for item in getElements() if UIAid(item, "ScrollingHost")), None)
			if panel:
				self.profile_panel_element = panel
				panel.firstChild.setFocus()
		elif self.menuChoiceName:
			if obj.role==Role.POPUPMENU or(obj.role == Role.LINK and obj.parent.name in ('Всплывающее окно', 'Popup')):
				send('DownArrow')
				return
			try:
				targetButton = next((i for i in obj.parent.children if i.name and i.childCount==1 and i.firstChild.name in self.menuChoiceName), None)
			except: targetButton = False
			self.menuChoiceName = False
			if targetButton:
				if conf.get('playMenuChoiceSound'):
					play("MenuChoice.wav")
				targetButton.doAction()
				if targetButton.firstChild.name==menuIcons["copy_image"]:
					muteMessage=True
				elif targetButton.firstChild.name==menuIcons["save_as"]:
					self.isSkipName+=1
				elif targetButton.firstChild.name==menuIcons["delete"] and chatToSetFocus:
					# значит удаляется чат, ставим фокус на кнопку подтверждения, а то он туда иногда не падает автоматически
					t=next((i for i in getElements() if i.role==Role.DIALOG and i.name.startswith('Удалить ')), None)
					tt=False
					if t:
						tt=next((i for i in t.children if UIAid(i, 'PrimaryButton')), None)
					if tt:
						tt.setFocus()
				elif chatToSetFocus:
					chatToSetFocus.setFocus()
					chatToSetFocus = None
			else:
				play('menuChoiceNotFound.wav')
				self.isSkipName+=1
				send('Escape')
			return
		if obj.role == Role.LISTITEM:
			try:
				if obj.parent.role != Role.GROUPING or obj.parent.parent.role != Role.LIST:
					cancelSpeech()
			except: pass
			if UIAid(obj, "Message_item"):
				# определили, что в фокусе сообщение
				lastMessageFocus=obj
				self.cache.save("last focus object", obj)
				# запоминаем список сообщений в кэш, чтобы getMessagesElement не перебирал элементы окна
				try:
					if UIAid(obj.parent.parent, 'Messages'):
						self.cache.save("messages", obj.parent.parent)
					elif UIAid(obj.parent, 'Messages'):
						self.cache.save("messages", obj.parent)
				except Exception:
					pass
				if self.ignoreList and conf.get('ignoreStatus'):
					# обрабатываем игнор
					i=obj.name.find('\r\n')
					if i!=-1:
						if obj.name[:i] in self.ignoreList:
							send(self.passDirection)
							if conf.get('playIgnoreSound'):
								play('ignoringMessage.wav')
							return
					if conf.get('ignoreStatus')==2:
						t=next((i.name for i in obj.children if UIAid(i, 'Reply')), None)
						if t:
							i=t.find(':')
							if t[:i] in self.ignoreList:
								send(self.passDirection)
								if conf.get('playIgnoreSound'):
									play('ignoringMessage.wav')
								return
				# обрабатываем имя сообщения
				chatWasJustEntered = False
				if self.commentsButtonWasJustPressed:
					# часто после нажатия на кнопку Комментарии фокус улетает на другое сообщение в чате, возвращаем его в комментарии
					self.commentsButtonWasJustPressed=False
					self.script_goToBeeginningOfCommentaries(None)
					return
				self.commentsButtonWasJustPressed=False
				if self.doNotUtterMessage:
					self.doNotUtterMessage=False
					return
				obj.name = self.actionMessageFocus(obj)
			elif UIAid(obj.parent, "ChatsList") or (obj.role==Role.LISTITEM and UIAid(obj.parent, 'ScrollingHost') and obj.parent.previous and obj.parent.previous.role==Role.BUTTON and obj.parent.previous.name==_tr('Дополнительные параметры')):
				# определили, что в фокусе чат в списке чатов или тема в списке тем суперчата
				if self.focusAfterExitingFromVideoOrPhoto:
					# значит попали сюда после закрытия окна медиа, возвращаем фокус на сообщение, в котором пробелом было открыто медиа
					t=self.focusAfterExitingFromVideoOrPhoto 
					self.focusAfterExitingFromVideoOrPhoto = None
					try:
						t.setFocus()
						return
					except: pass
				obj.name = self.actionChatElementInFocus(obj)
				self.cache.save("last focused chat", obj)
			elif UIAid(obj.parent, "ScrollingHost"):
				if obj.name == "" and obj.childCount != 0 and not UIAid(obj.parent.parent.firstChild, 'TabListView'):
					# последнее условие - костыль для проверки, что это не параграф в телеграфе. А вообще зачем этот блок нужен не знаю, надо разгрести
					for item in obj.children: obj.name+=item.name
				elif obj.name.startswith("inlineQueryResult"):
					# Processing inline results
					name = [item.name for item in obj.children if item.name != ""]
					obj.name = ". ".join(name)
			elif obj.name == "Unigram.ViewModels.MessageViewModel": obj.name = obj.firstChild.name
			elif obj.name.startswith("EETypeRva"): obj.name = ", ".join([item.name for item in obj.children[1:]])
			# elif obj.name == "Unigram.Entities.StoragePhoto": obj.name = _("Image")
			elif obj.name == "Unigram.Entities.StoragePhoto": obj.name = _("Изображение")
			elif obj.name == "Unigram.ViewModels.Folders.FilterFlag": obj.name = obj.children[1].name
			elif obj.name.startswith("chatTheme {"): obj.name = obj.firstChild.name
			elif obj.name.startswith("forumTopic {\n  info = forumTopicInfo {"):
				labels = [label.name for label in obj.children if UIAid(label, "TitleLabel", "BriefInfo", "TimeLabel") ]
				obj.name = ". ".join((labels[0], labels[2], labels[1]))
			elif UIAid(obj.parent, 'Reactions') and obj.parent.role==Role.LIST:
				# Иногда пропадает озвучка реакций под сообщением, аналогично озвучке ссылки. Поэтому аналогично ссылке, озвучиваем принудительно, предварительно заглушив стандартную озвучку через оверлей класс
				message(obj.name)
		elif obj.role == Role.EDITABLETEXT:
			# запоминаем поле ввода сообщения в кэш, чтобы скрипты не искали его перебором элементов окна
			if UIAid(obj, "TextField"):
				self.cache.save("message box", obj)
			try:
				if UIAid(obj, "TextField") and UIAid(obj.next.next, 'ButtonAttach'):
					# значит это поле редактирования сообщения
					obj.name=' '
					# убираем лишнее слово "Сообщение"
					obj.description=''
					if conf.get('messageFieldSound'):
						obj.roleText=' '
						play('messageEditor.wav')
					# ВАЖНО: obj.previous может быть None, и тогда цепочка previous.previous
					# падала с AttributeError (раньше это глушилось внешним except: pass).
					prev = obj.previous
					prev2 = prev.previous if prev is not None else None
					if (prev is not None and UIAid(prev, 'ComposerHeaderCancel')) or (prev2 is not None and UIAid(prev2, 'ComposerHeaderCancel')):
						# значит это либо ответ, либо изменение сообщения, делаем имя, чтобы это объявить
						isEdit = (prev is not None and prev.name=='Отмена редактирования') or (prev2 is not None and prev2.name=='Отмена редактирования')
						obj.name='Изменить. ' if isEdit else 'Ответ. '
					if self.uploadingFile:
						# значит только что был отправлен на upload файл, запускаем объфозвучку прогресса
						self.uploadingFile=False
						t=self.getMessagesElement()
						if t and t.lastChild.firstChild.name.endswith(', Отправка') and t.lastChild.firstChild.firstChild.value.endswith('%'):
							tt=t.lastChild.firstChild.firstChild
							threading.Thread(target=self.playDownloadProgressIndication, args=(tt, 'upload')).start()							
			except: pass
		elif obj.role == Role.LINK:
			try:
				if UIAid(obj, "Button", "Download") and UIAid(obj.parent.parent.parent, "Messages"):
					# Announcing the name and size of the file when the focus is on the button to open or download this file
					def action(title, subtitle):
						arr = subtitle.split(" - ")
						for index, value in enumerate(arr):
							# if ":" in value: arr[index] = _("Duration")+": "+arr[index]
							if ":" in value: arr[index] = _("Продолжительность")+": "+arr[index]
							# else: arr[index] = _("Size")+": "+arr[index]
							else: arr[index] = _("Размер")+": "+arr[index]
						subtitle = ". ".join(arr)
						return ": "+title+". "+subtitle
					if UIAid(obj.next, "Title") and UIAid(obj.next.next, "Subtitle"): obj.name += action(obj.next.name, obj.next.next.name)
					elif UIAid(obj.next.next, "Title") and UIAid(obj.next.next.next, "Subtitle"): obj.name += action(obj.next.next.name, obj.next.next.next.name)
				elif UIAid(obj.parent, "TextBlock", "Message"):
					cancelSpeech()
					if conf.get("beepOnMessagesWithLink"):
						bp('link')
					message(obj.name)
			except: pass
		elif obj.role == Role.BUTTON:
			try:
				# Add a label to unmute the microphone on a voice call
				# Add a label to turn on the camera on a voice call
				if UIAid(obj, "Audio") and obj.firstChild.name == "\ue720" and UIAid(obj.next, "AudioInfo"): obj.name = obj.next.name
				# elif UIAid(obj, "Video") and obj.firstChild.name == "\ue963": obj.name = _("Enable video")
				elif UIAid(obj, "Video") and obj.firstChild.name == "\ue963": obj.name = _("Включить видео")
				# elif UIAid(obj, "Video") and obj.firstChild.name == "\ue964": obj.name = _("Disable video")
				elif UIAid(obj, "Video") and obj.firstChild.name == "\ue964": obj.name = _("Выключить видео")
			except: pass
		elif obj.role == Role.TOGGLEBUTTON:
			try:
				# Checking if a toggle button is an answer option in a vote
				if "reactionTypeEmoji {" in obj.name:
					obj.name = reReactionEmoji.sub(r"\g<1>\g<2>", obj.name)
				if UIAid(obj.firstChild, "Loading")  and UIAid(obj.lastChild, "Votes") and obj.childCount == 3: obj.name = self.processingOfAnswerOptionsInSurveys(obj)
			except: pass
		if obj.name == "" and not UIAid(obj.parent.parent.firstChild, 'TabListView'):
			# еще одно такое место - последнее условие - костыль для проверки, что это не параграф в телеграфе. А вообще зачем этот блок нужен не знаю, надо разгрести
			if obj.firstChild and obj.firstChild.name in labelsInButtons: # If the button contains an icon, check if the dictionary contains the label for that icon
				obj.name = labelsInButtons[obj.firstChild.name]
			elif hasattr(obj, 'UIAAutomationId') and obj.UIAAutomationId in labelsForButtons: # If the button has a label, separate it by words and assign it as the item name
				obj.name = labelsForButtons[obj.UIAAutomationId]
			elif hasattr(obj, 'UIAAutomationId')and obj.UIAAutomationId:
				obj.name = ''.join(' ' + char.lower() if char.isupper() else char for char in obj.UIAAutomationId)
				obj.name = "".join(obj.name[1:]).capitalize()
			elif obj.childCount > 1:
				name = [item.name for item in obj.children if item.name != ""]
				obj.name = "/. ".join(name)
		if obj.name=='Чаты' and  UIAid(obj.parent, 'Navigation'):
			# обход бесполезного пункта "Чаты"
			if conf.get('hideSettingsButton'):
				self.sendLastTabDirection()
			else:
				obj.next.setFocus()
			return
		if conf.get('hideSettingsButton') and obj.name=='Настройки' and  UIAid(obj.parent, 'Navigation'):
			# обход кнопки Настройки, на которую иногда фокус падает сам по себе
			self.script_toChatList(None)
			return
		if accountWasJustSwitched and obj.name=='Открыть меню навигации':# and UIAid(obj, 'Photo'):
			# иногда после смены эккаунта фокус улетает на кнопку Меню, отправляем в список чатов
			accountWasJustSwitched=False
			self.script_toChatList(None)
		try:
			if conf.get('playSearchResultSound') and UIAid(obj.parent, 'ItemsHost') and isUnigramWindowAbove(obj.parent):
				# звук на результатах поиска в глобальном поиске
				bp('search results')
		except:
			pass
		nextHandler()

	def chooseNVDAObjectOverlayClasses(self, obj, clsList):
		# считаем количество вызовов чуза
		self.chooseCount+=1

		# ведем лог объектов, на которых срабатывает чуз, в файле z.txt. Обновляется после каждого обнуления счетчика chooseCount
		# if self.chooseCount==1:
			# try: os.remove(r'C:\Users\a\AppData\Roaming\nvda\addons\unigramPlusRussianMod\appModules\z.txt')
			# except: pass
		# with open(r'C:\Users\a\AppData\Roaming\nvda\addons\unigramPlusRussianMod\appModules\z.txt', 'a', encoding='utf-8') as file:
			# file.write(f"{self.chooseCount}\n")
			# file.write('name: '+obj.name+'\n')
			# file.write('uid: '+obj.UIAAutomationId+'\n')
			# file.write('role: '+obj.role.name+'\n')
		try:
			if obj.role == Role.LISTITEM and obj.isFocusable:
				if obj.name:
					if UIAid(obj.parent, "ChatsList"):
						clsList.insert(0, ChatListItem)
						return
					elif UIAid(obj.parent, 'ListAutocomplete'):
						# укорачиваем имя сообщения в списке результатов поиска в чате
						clsList.insert(0, MessageInSearchResults)
					elif UIAid(obj.parent, 'ItemsHost') and isUnigramWindowAbove(obj.parent):
						# укорачиваем имя чата в результатах поиска
						clsList.insert(0, ChatInSearchResults)
						return
					# elif obj.name=='Telegram.Td.Api.SavedMessagesTopic' and obj.childCount>1 and UIAid(obj.children[1], 'TitleLabel'):
						# починка озвучки названия тем при группировки "по темам" в Избранном
						# clsList.insert(0, TopicNameInFavoritesWhenGrouppedByTopics)
						# return
					elif UIAid(obj.parent, 'ChatFolders'):
						# обрабатываем озвучку папок
						clsList.insert(0, FolderItem)
						return
					elif UIAid(obj.parent, 'ChatsPanel') and obj.parent.parent.role==Role.DIALOG or UIAid(obj.parent, 'ForumList'):
						clsList.insert(0, chatItemInForwardDialog)
						return

					# сообщение в списке сообщений в чате
					try:
						if cutMessage(obj.name)['tail'] or (obj.parent.role == Role.LISTITEM and obj.parent.location.width > 800) or UIAid(obj.parent.parent, 'Messages'):
							clsList.insert(0, MessageListItem)
							return
					except: pass
					if UIAid(obj.parent, 'Accounts'):
						# это элемент списка эккаунтов в настройках
						clsList.insert(0, AccountToChoose)
						return
					if (obj.parent.previous.name=='Закрыть поиск' or UIAid(obj.parent.previous, 'SearchButton')) and UIAid(obj.parent.next, 'VerticalScrollBar'):
						# сообщение во вкладках медиа, файлы, ссылки и т.д. в профиле чата
						clsList.insert(0, MessageListItem)
						return
					if UIAid(obj.parent, 'ScrollingHost') and hasattr(obj.parent, 'next') and UIAid(obj.parent.next, 'ChatsList'):
						# делаем в списке тем суперчата такое же поведение, как в списке чатов
						clsList.insert(0, ChatListItem)
						return
				else:
					# некоторые абзацы в Телеграфе не озвучиваются, поэтому чиним
					clsList.insert(0, EmptyNameOfListItem)
					return
			elif obj.role==Role.BUTTON:
				if (UIAid(obj, 'Overlay', 'Download', 'Button') or obj.name==_tr('Загрузка')) and (UIAid(obj.parent, 'Message_item') or UIAid(obj.parent.parent, 'Message_item') or UIAid(obj.parent.parent.parent, 'Message_item')):
					# это кнопка прикрепленного к сообщению файла
					clsList.insert(0, MediaButton)
					return
				elif UIAid(obj, "Profile") and obj.name!='Мой профиль':
					# проверку имени поставил, потому что с таким именем и с таким же UIAid есть кнопка в настройках, а для нее другой оверлей
					self.cache.save("profile name", obj)
					return
				elif obj.parent.role==Role.GROUPING and obj.parent.name.startswith(_tr('Удалить')):
					if 'чат' in obj.parent.name and UIAid(obj, 'PrimaryButton'):
						clsList.insert(0, DeleteChatButton)
					elif obj.name in (_tr('Удалить'), _tr('Отмена')) and UIAid(obj, 'PrimaryButton', 'SecondaryButton') and _tr('сообщени') in obj.parent.name:
						clsList.insert(0, DeleteMessageButton)
				elif UIAid(obj, "Explanation"):
					clsList.insert(0, ExplanationCorrectAnswerInQuiz)
					return
				elif obj.name=='Непрочитанные сообщения':
					# отдельно метим кнопку Непрочитанные сообщения, чтобы укоротить имя
					clsList.insert(0, UnreadMessagesButton)
					return
				elif (UIAid(obj.parent.parent, 'Messages')
					or (any(s in obj.name for s in (
						_tr(' добавил(а)'), _tr('  закрепил(а)'), _tr(' вступил(а) '), _tr(' теперь в группе'), _tr(' покинул(а) группу'),
						_tr('Началась трансляция'), _tr('Видеочат завершен'), _tr(' начал(а) видеочат'), _tr('Вы завершили видеочат'),
						_tr(' закрыл(а) тему'), _tr(' возобновил(а) тему'), _tr(' изменил(а)'), _tr('Сегодня'),  _tr('Непрочитанные сообщения')
					)) or isDateLabel(obj.name))):
					# метим кнопки "закрепил(а)", " вступил(а) " и т.п. как сообщение, чтобы на них тоже срабатывал скрипт стрелки вниз для озвучивания конца чата
					clsList.insert(0, MessageListItem)
					return
				elif UIAid(obj, 'AddAccount'):
					clsList.insert(0, AddAccountButton)
				if isItemInSettingsPanel(obj):
				# пункт в меню настроек, чтобы по заходу в него фокус сразу падал на значимый элемент
					clsList.insert(0, ItemInSettingsPanel)
					return
				elif UIAid(obj, 'VolumeButton') and obj.next.role==Role.UNKNOWN and UIAid(obj.next, 'VolumeSlider'):
					# ненужная кнопка в видеоплеере, которая делает то же самое, что кнопка "Пауза", но мусорит объявлением при открытии видеоплеера
					clsList.insert(0, MuteFocus)
					return
				elif obj.parent.role==Role.GROUPING and obj.parent.name.startswith('Отправить '):
					# кнопка в окне диалога отправки файлов
					clsList.insert(0, SendingFileWindow)
					return
			elif obj.role==Role.LINK:
				if obj.parent.role==Role.STATICTEXT and UIAid(obj.parent.parent, 'Message_item'):
					# При фокусировке на ссылке в сообщении повторно озвучивается текст сообщения. Убираем озвучку фокуса, а в основном gainFocus принудительно озвучиваем имя объекта ссылки.
					clsList.insert(0, MuteFocus)
					return
				elif (UIAid(obj, 'Icon') and isUnigramWindowAbove(obj, 2)) or (conf.get("hideStories") and obj.name.startswith("История от ") and obj.childCount and obj.name[11:].startswith(obj.lastChild.name)):
					# заглушаем имя Истории и ссылки Icon, чтобы синтезатор не цыкал при обходе
					clsList.insert(0, MuteFocus)
					return
				elif UIAid(obj, 'IdentityRoot') and hasattr(obj, 'previous') and UIAid(obj.previous, 'Title'):
					clsList.insert(0, ChatNameInTheOpenProfile)
			elif obj.role == Role.EDITABLETEXT:
				if UIAid(obj, "TextField") and conf.get("action_when_pressing_up_arrow_in_text_field") != "normal":
					# Add processing for pressing the up arrow key to the message input field
					clsList.insert(0, EditableText)
					return
				elif obj.parent.role==Role.GROUPING and obj.parent.name.startswith('Отправить '):
					# поле редактирования в окне диалога отправки файлов
					clsList.insert(0, SendingFileWindow)
					return
			elif obj.role == Role.PROGRESSBAR:
				# убираем штатную обработку прогрессбара, но только если она там есть
				if clsList:
					clsList.pop(0)
				return
			elif obj.role == Role.RADIOBUTTON:
				if obj.parent.parent.childCount > 3 and UIAid(obj.parent.parent.children[3], 'TranslateChatsLock'):
				# Вешаем на радиокнопки выбора языка свой обработчик активации кнопки (по пробелу),
				# который будет перезагружать таблицу переводов в _tr
					clsList.insert(0, LanguageRadioButton)
					return
			elif obj.role==Role.STATICTEXT and obj.name in ('Соединение... ', 'Подключение прокси... ') and conf.get('announceConnecting') != 'speech':
				clsList.insert(0, ConnectingAnnounceMode)
			elif obj.role==Role.MENUITEM and obj.name in ('Скрыть имя отправителя', 'Отправить без звука', 'Когда будет в сети'):
				clsList.insert(0, optionalMenuItemsWhenForwarding)
			elif obj.role==Role.UNKNOWN and UIAid(obj, 'VolumeSlider') and obj.name=='Seek':
				# ненужный ползунок Seek в видеоплеере, который непонятно что делает, но мусорит объявлением при открытии видеоплеера
				clsList.insert(0, MuteFocus)
			elif obj.role==Role.LIST and UIAid(obj, 'Messages'):
				clsList.insert(0, MessagesContainer)
		except Exception:
			# Раньше здесь стояло молчаливое `except Exception as e:` с закомментированной
			# диагностикой, из-за чего любые ошибки в этом методе полностью терялись.
			# Теперь хотя бы пишем их в лог NVDA в режиме debug.
			log.debugWarning(
				f"UnigramPlus: ошибка в chooseNVDAObjectOverlayClasses для объекта "
				f"name={getattr(obj, 'name', '?')!r}, role={getattr(getattr(obj, 'role', None), 'name', '?')}",
				exc_info=True,
			)
		self.chooseFalseCount += 1

	@script(gestures=['kb:Alt+Shift+Home', 'kb:Alt+Shift+End'])
	def script_switchIgnoreMod(self, gesture):
		if not self.ignoreList:
			message('Список игнорирования пуст')
			return
		i = conf.get('ignoreStatus')
		if 'end' in gesture.identifiers[0]:
			i = 2 if i==0 else i-1
		else:
			i = 0 if i==2 else i+1
		if i==0:
			message('Режим игнорирования отключен')
		elif i==1:
			message('Режим игнорирования')
		else:
			message('Игнорировать вместе с ответами')
		conf.set('ignoreStatus', i)

	@script(gestures=['kb:Alt+Shift+LeftArrow', 'kb:Alt+Shift+RightArrow'])
	def script_scrollIgnoreList(self, gesture):
		if not self.ignoreList:
			message('Список игнорирования пуст')
			return
		if not self.currentIgnoredName:
			self.currentIgnoredName=self.ignoreList[0]
			message(self.currentIgnoredName)
			return
		i=self.ignoreList.index(self.currentIgnoredName)
		if 'left' in gesture.identifiers[0]:
			if i>0:
				self.currentIgnoredName=self.ignoreList[i-1]
		else:
			if i+1 < len(self.ignoreList):
				self.currentIgnoredName=self.ignoreList[i+1]
		message(self.currentIgnoredName)

	# Remove From ignore list
	@script(description=_('Удалить из игнор-листа'), gesture='kb:Alt+Shift+PageUp')
	def script_removeFromIgnoreList(self, gesture):
		if not self.ignoreList:
			message('Список игнорирования пуст')
			return
		if getLastScriptRepeatCount() == 1:
			self.ignoreList.clear()
			saveIgnoreList(self.ignoreList)
			message('Список игнорирования очищен')
			return
		if not self.currentIgnoredName:
			if len(self.ignoreList)==1:
				self.currentIgnoredName=self.ignoreList[0]
			else:
				message('Выберите ник для отмены игнорирования')
				return
		s=self.currentIgnoredName
		i=self.ignoreList.index(self.currentIgnoredName)
		if i+1 < len(self.ignoreList):
			self.currentIgnoredName=self.ignoreList[i+1]
		elif i>0:
			self.currentIgnoredName=self.ignoreList[i-1]
		else:
			self.currentIgnoredName=None
		self.ignoreList.remove(s)
		saveIgnoreList(self.ignoreList)
		message('Отменить игнорирование '+s)
		if not self.ignoreList:
			message('Список игнорирования пуст')

	@script(gestures=['kb:Shift+Tab', 'kb:Tab'])
	def script_logTabDirection(self, gesture):
		# заодно останавливаем непрерывное чтение чата
		self.continuousChatReading=False
		gesture.send()
		self.tabWasJustPressed=True
		self.lastTabDirection = 'Shift+Tab' if 'shift' in gesture.identifiers[0] else 'Tab'

	def sendLastTabDirection(self):
		self.tabWasJustPressed=True
		send(self.lastTabDirection)


	@script(description=_('Озвучить текущее время воспроизведения: '), gesture="kb:ALT+Shift+S")
	def script_sayPlaybackCurrentTime(self, gesture):
		slider=next((i for i in getElements() if UIAid(i, 'Slider') and i.name=='Seek'), None)
		if slider:
			message(slider.value)
		else:
			message(_tr('Нет воспроизведения'))

	# The function of changing the playback speed of a voice message
	# @script(description=_("Increase/decrease the playback speed of voice messages"), gesture="kb:ALT+S")
	@script(description=_("Увеличить или уменьшить скорость воспроизведения голосовых сообщений"), gesture="kb:ALT+S")
	def script_selectPlaybackSpeed(self, gesture):
		targetButton = next((item for item in getElements() if item.role == Role.BUTTON and UIAid(item, "SpeedButton")), None)
		els = getElements()
		if not targetButton and els and els[0].role == Role.WINDOW:
			targetButton = next((item for item in els[0].children if item.role == Role.BUTTON and UIAid(item, "SpeedButton")), None)
		if targetButton:
			targetButton.doAction()
			return
		# если дошли сюда, то аудиоплеера нет, проверяем видеоплеер
		try:
			playerObjects=api.getForegroundObject().children[1].children[1].children
			if not playerObjects:
				playerObjects =api.getForegroundObject().children[1].children[0].children 
			t=next((i for i in playerObjects if UIAid(i, 'SettingsButton') and i.previous and UIAid(i.previous, 'CompactButton', 'FullScreenButton')), None)
			if t:
				t.doAction()
				sleep(0.1)
				send('downArrow')
				sleep(0.1)
				send('rightArrow')
				sleep(0.1)
				send('downArrow')
				sleep(0.1)
				send('downArrow')
				return
		except:
			beep(999,199)
			pass
		# если дошли сюда, то ничего не играет
		message(_tr('Нет воспроизведения'))

	# Audio player close function
	# @script(description=_("Close audio player"), gesture="kb:ALT+E")
	@script(description=_("Закрыть аудио плеер"), gesture="kb:ALT+E")
	def script_closingVoiceMessage(self, gesture, isMessage = True):
		# try: targetButton = next((item for item in getElements()[1:] if item.previous.role == Role.TOGGLEBUTTON and UIAid(item.previous, "ShuffleButton")), None)
		# except: targetButton = False
		targetButton = next((i for i in getElements() if i.role==Role.BUTTON and (i.name in ['Закрыть аудиоплеер', 'Close audio player'])), None)
		if targetButton:
			lastFocus = api.getFocusObject()
			targetButton.doAction()
			lastFocus.setFocus()
			message(_tr("Плеер закрыт"))
			return
		# если чат открыт в отдельном окне, то плеер не появляется, а бегунок идет в самом сообщении, тогда просто нажимаем на Паузу
		try:
			targetButton=None
			msgLst=next((i for i in getElements() if UIAid(i, 'Messages') and i.role==Role.LIST), None)
			if msgLst:
				for i in msgLst.children:
					if 'Голосовое' in i.name or 'Музыка' in i.name:
						for j in i.firstChild.children:
							if UIAid(j, 'Button') and j.name=='Пауза' and j.next and UIAid(j.next, 'Progress', 'Title'):
								targetButton=j
								break
						if targetButton:
							break
			if targetButton:
				lastFocus = api.getFocusObject()
				targetButton.doAction()
				lastFocus.setFocus()
				message(_tr("Стоп"))
				return
		except: pass
		message(_tr('Кнопка не найдена'))

	# Voice message pause function
	@script(description=_("Приостановить или возобновить голосовое сообщение которое воспроизводится в данный момент"), gesture="kb:ALT+P")
	def script_pauseVoiceMessage(self, gesture):
		targetButton = next((item for item in getElements() if item.role == Role.BUTTON and UIAid(item, "PlaybackButton")), None)
		if targetButton:
			lastFocus = api.getFocusObject()
			targetButton.doAction()
			lastFocus.setFocus()
			return
		# если чат открыт в отдельном окне, то плеер не появляется, а бегунок идет в самом сообщении 
		try:
			targetButton=None
			msgLst=next((i for i in getElements() if UIAid(i, 'Messages') and i.role==Role.LIST), None)
			if msgLst:
				for i in msgLst.children:
					if 'Голосовое' in i.name or 'Музыка' in i.name:
						for j in i.firstChild.children:
							if UIAid(j, 'Button') and j.name=='Пауза' and j.next and UIAid(j.next, 'Progress', 'Title'):
								targetButton=j
								break
						if targetButton:
							break
			if targetButton:
				lastFocus = api.getFocusObject()
				targetButton.doAction()
				lastFocus.setFocus()
				message(_tr("Стоп"))
				return
		except: pass
		message(_tr('Нет воспроизведения'))

	# Go to chat list
	@script(description=_("Переместить фокус в список чатов"), gesture="kb:ALT+1")
	def script_toChatList(self, gesture, arg = False):
		self.continuousChatReading=False
		# при двойном нажатии ищем открытый список тем суперчата, и, если он есть, переходим в него
		if getLastScriptRepeatCount() == 1:
			t=next((i for i in getElements() if UIAid(i, 'ScrollingHost') and hasattr(i, 'next') and UIAid(i.next, 'ChatsList') and i.childCount), None)
			if t:
				t.firstChild.setFocus()
			else:
				message(_tr('Нет списка тем'))
			return
		# сначала обрабатываем контакты. потому что из контактов тоже улетит в список чатов
		try:
			f=next((i for i in getElements() if i.role==Role.DIALOG and i.name=="Контакты"), None)
			if f and f.lastChild.previous.children[4].name=="Изменить сортировку" and f.lastChild.previous.children[5]:
				f.lastChild.previous.children[5].setFocus()
				return
		except: pass
		# переходим в список чатов
		obj = api.getFocusObject()
		lastFocusChatElement = self.cache.get("last focused chat")
		if lastFocusChatElement and lastFocusChatElement.location and lastFocusChatElement.location.width:
			if obj == lastFocusChatElement: message(obj.name)
			else: lastFocusChatElement.setFocus()
			return
		# с версии 11.2.13 прежний механизм не всегда работает. Делаю альтернативу.
		o=next((i for i in getElements() if UIAid(i, "ChatsList")), None)
		if o:
			if o.firstChild:
				o.firstChild.setFocus()
				if o.firstChild.next:
					self.isSkipName+=1
					send('DownArrow')
					send('UpArrow')
				else:
					message(self.actionChatElementInFocus(o.firstChild))
			else: message(_tr("Список чатов пуст"))
			return
		###
		# фокус на первый пункт в списке настроек
		try:
			t=next((i for i in getElements() if UIAid(i, 'ScrollingHost') and i.childCount>5), None)
			if t:
				tt=next((i.firstChild for i in t.children if UIAid(i, 'Navigation') and i.childCount and i.firstChild.childCount and i.firstChild.name==i.firstChild.firstChild.name), None)
				if tt:
					tt.setFocus()
					return
		except: pass
		# фокус на начало текста в телеграфе
		try:
			f=next((i.lastChild.firstChild.next for i in getElements() if i.role==Role.TABCONTROL and UIAid(i, "Navigation")
				and UIAid(i.lastChild, "ScrollingHost") and i.lastChild.firstChild.next.firstChild.role==Role.STATICTEXT
				and i.lastChild.firstChild.next.name==i.lastChild.firstChild.next.firstChild.name
				), None)
			if f:
				f.setFocus()
				return
		except: pass
		message(_tr('Список чатов не найден'))
		return

	# Go to the last message in the chat
	@script(description=_("Переместить фокус к последнему сообщению в открытом чате"), gesture="kb:ALT+2")
	def script_toLastMessage(self, gesture):
		self.continuousChatReading=False
		focusObj = api.getFocusObject()
		# ищем кнопку Перейти в конец
		t=next((i for i in getElements() if UIAid(i, 'MessagesButton')), None)
		if t:
			t.doAction()
			self.goToEndButtonWasJustPressed=True
			if conf.get("lastMessageSound") and UIAid(focusObj, "Message_item") and lastMessageInTheChat(focusObj):
				play('end of chat sound')
			return
		# раз кнопки Перейти в конец нет, то переходим к последнему сообщению на экране
		obj = self.getMessagesElement()
		try:
			obj.lastChild.setFocus()
			send("end")
			if UIAid(focusObj, "Message_item") and lastMessageInTheChat(focusObj):
				if conf.get("lastMessageSound"):
					play('end of chat sound')
				message(focusObj.name)
			return
		except:
			if obj and not obj.lastChild:
				message(_tr("Этот чат пустой"))
				return
		try:
		# переход к кнопкам в открытом профиле пользователя
			item = next((i for i in getElements() if UIAid(i, "ScrollingHost") and i.childCount>5), None)
			if item:
				for i in item.children:
					if i.name=="Открыть чат" and i.role==Role.BUTTON:
						i.setFocus()
						return
		except:  pass
		
		profile_panel = self.getProfilePanel()
		if profile_panel:
			profile_panel.setFocus()
			return
		sp= getSettingsPanel()
		if sp:
			# когда есть Истории, то при нажатии Alt+2 в списке чатов, скрипт доходит до сюда
			# поэтому тут вставляем обход Истории.
			try:
				if not conf.get("hideStories") or not( (sp.name.startswith("История от ") and sp.name.endswith(sp.children[2].name) or sp.name=='Моя история') and UIAid(sp.parent, 'ScrollingHost')):
					sp.setFocus()
					return
			except: pass
		message(_tr("Нет открытого чата"))

	@script(description='Перейти к началу комментариев. ', gesture='kb:Alt+0')
	def script_goToBeeginningOfCommentaries(self, gesture):
		m=self.getMessagesElement()
		try:
			m.children[0].setFocus()
			send('home')
			send('DownArrow')
			send('DownArrow')
		except: pass

	# Обработка переключения папок по Control+цифра
	@script(gestures=[f"kb:control+{i}" for i in range(10)])
	def script_switchFolder(self,gesture):
		global folderWasJustSwitched
		self.continuousChatReading=False
		folderWasJustSwitched=True
		try:
			i=int(gesture.displayName[-1]) # такая цифра была нажата с контролом
			if i==0:
				message(_tr("Избранное"))
				gesture.send()
				sleep(0.1)
				self.script_toLastMessage(None)
				return
			elif i==9:
				message(f'{_tr("Архив")}. ')
				gesture.send()
				sleep(0.1)
				self.cache.clear("last focused chat")
				self.script_toChatList(None)
				return
			else:
				gesture.send()
				sleep(0.1)
				o=next((t for t in getElements() if UIAid(t, 'ChatFolders', 'ChatFoldersSide')), None)
				if o and 1<=i<=len(o.children):
					message(o.children[i-1].name)
					self.cache.clear("last focused chat")
					self.script_toChatList(None)
				return
		except: gesture.send()

	# установка папки по умолчанию
	@script(description=_("Переместить фокус к списку папок"), gesture="kb:SHIFT+ALT+4")
	def script_setDefaultFolder(self, gesture):
		self.continuousChatReading=False
		# Проверяем, если уже стоим в панели папок на какой-то папке, то делаем эту папку папкой по умолчанию
		f=api.getFocusObject()
		if f.firstChild and f.name.startswith(f.firstChild.name[:-2]) and UIAid(f.parent, 'ChatFolders', 'ChatFoldersSide'):
			conf.set("defaultChatFolderIndex", f.parent.children.index(f))
			message(f'{_tr("Установлена по умолчанию")}. ')
			return
		#####

	# @script(description=_("Move focus to list of chat folders"), gesture="kb:ALT+4")
	@script(description=_("Переместить фокус к списку папок"), gesture="kb:ALT+4")
	def script_toTabsFolder(self, gesture):
		self.continuousChatReading=False
		# начиная с версии unigram 11.2.13 прежняя структура не работает, делаем по-новой
		try:
			t=next((o for o in getElements() if UIAid(o, 'ChatFolders', 'ChatFoldersSide')), None)
			target=next((f for f in t.children if State.SELECTED in f.states), None)
			if target:
				target.setFocus()
			else: message(f'{_tr("Список папок не найден")}. ')
		except: pass

	# @script(description=_("Move focus to the list of group threads"), gesture="kb:ALT+6")
	# @script(description=_("Переместить фокус к списку обсуждений в группах"), gesture="kb:ALT+6")
	def script_moveFocusToListThreads(self, gesture):
		self.continuousChatReading=False
		try:
			branch_list = next((i for i in getElements() if i.role==Role.LIST and UIAid(i, 'ScrollingHost' )
					and hasattr(i, 'previous') and hasattr(i.previous, 'previous') and hasattr(i.previous.previous, 'previous')
					and i.previous.role==Role.BUTTON and UIAid(i.previous.previous, 'SearchOption') and UIAid(i.previous.previous.previous, 'Profile')), None)
			if branch_list:
				branch_list.firstChild.setFocus()
			else: message(_tr('Нет списка тем'))
		except: pass

	def getProfilePanel(self):
		list = self.profile_panel_element
		if not list or not list.location.width:
			list = next((item for item in getElements() if (item.role == Role.LIST and UIAid(item, "ScrollingHost") and item.firstChild and UIAid(item.firstChild, "Photo", "Segments")) or (item.role == Role.LINK and UIAid(item, "Photo") and UIAid(item.next, "Title"))), None)
		if not list:
			return False
		if UIAid(list, "Photo"):
			# If the profile does not contain any tabs, then the focus is set to the profile photo
			return list
		self.profile_panel_element = list
		list2 = list.firstChild
		while list2:
			if list2.role == Role.LIST:
				# Now we find the selected element to set focus on it
				return next((item for item in list2.children if State.SELECTED in item.states), list2.firstChild)
			list2 = list2.next
		return list.firstChild

	# @script(description=_("Move focus to open profile"), gesture="kb:ALT+5")
	@script(description=_("Переместить фокус к открытому профилю"), gesture="kb:ALT+5")
	def script_toOpenProfile(self, gesture):
		self.continuousChatReading=False
		# если открыт профиль чата или пользователя, быстрый переход к актуальным элементам
		try:
			tFocus=None
			item = next((i for i in getElements() if UIAid(i, "ScrollingHost") and i.childCount>5), None)
			if item:
				for i in item.children:
					if UIAid(i, "Navigation") and i.role==Role.LIST:
						# если открыт профиль чата
						tFocus=i.firstChild
						break
					elif i.name=="Открыть чат" and i.role==Role.BUTTON:
						# если открыт профиль пользователя
						tFocus=i
						break
			if tFocus: tFocus.setFocus()
			else: message(f'{_tr("Нет открытого профиля")}. ')
		except: pass

	def getProfile(self):
		''' нужна для скриптов Alt+T и Alt+Shift+T
		возвращает кортеж: первый элемент — объект профиля открытого чата, второй — строка isGroupCall
		'''
		obj = self.cache.get("profile name")
		if obj and obj.location.width != 0:
			return (obj, None)
		for item in getElements():
			if item.role == Role.BUTTON and UIAid(item, "Profile"):
				self.cache.save("profile name", item)
				return (item, None)
			elif item.role == Role.LINK and UIAid(item, "GroupCall"):
				return (None, item.firstChild.name)
		return(None, None)
	@script(description=_("Произнести название и статус открытого чата"), gesture="kb:ALT+T")
	def script_readProfileName(self, gesture):
		self.continuousChatReading=False
		def removePremium(strng):
			if not conf.get("sayPremiumInChatList"):
				ndx = strng.rfind(", Premium-аккаунт")
				if ndx != -1:
					strng=strng[:ndx]+strng[ndx+len(", Premium-аккаунт"):]
			return strng

		(title, isGroupCall) = self.getProfile()
		if getLastScriptRepeatCount() == 1:
			try:
				if title:
					api.copyToClip(title.firstChild.name)
					message(title.firstChild.name+' Скопировано')
				elif isGroupCall:
					api.copyToClip(isGroupCall)
					message(isGroupCall+' Скопировано')
				else:
					message(_tr('Нет открытого чата'))
			except: pass
			return
		if title:
			displayName = title.name
			if displayName.endswith('…'):
				displayName = displayName[:-1]
			try:
				origTitle = title.firstChild.name if title.firstChild else None
				alias = chatAliases.getAlias(origTitle)
				if origTitle and alias and displayName.startswith(origTitle):
					displayName = alias + displayName[len(origTitle):]
			except Exception:
				pass
			message(removePremium(displayName))
			if isGroupCall: message(isGroupCall)
		else:
			message(_tr('Нет открытого чата'))

	# Toggle the chat activity tracking mode
	@script(description=_('Переключение режима отслеживания активности чата. '), gesture='kb:Alt+Shift+T')
	def script_copyProfileName(self, gesture):
		if Title_change_tracking.toggle(self.cache):
			message(_tr("Отслеживание активности чата включено"))
		else:
			message(_tr('Отслеживание активности чата выключено'))

	@script(description=_("Переместить фокус к метке 'Непрочитанные сообщения'"), gesture="kb:ALT+3")
	def script_goToTheLastUnreadMessage(self, gesture):
		messages = self.getMessagesElement()
		try: lastObj = messages.lastChild
		except:
			if not messages: message(_tr('Нет открытого чата'))
			elif not messages.lastChild: message(_tr('Этот чат пустой'))
			return False
		targetButton = False
		while lastObj:
			if lastObj.firstChild and lastObj.firstChild.role== Role.BUTTON  and lastObj.firstChild.name in (unreadMessagesButtonName, _tr('Непрочитанные сообщения')):
				targetButton = lastObj
				break
			else: lastObj = lastObj.previous
		if targetButton: targetButton.setFocus()
		else: message(_tr('Кнопка не найдена'))

	@script(description=_("Позвонить если это контакт, или войти в голосовой чат если это группа"), gesture="kb:shift+alt+C")
	def script_call(self, gesture):
		self.continuousChatReading=False
		try: targetButton = next((item for item in getElements() if (item.role == Role.BUTTON and UIAid(item, "Call")) or (item.role == Role.LINK and UIAid(item, "GroupCall")) or (item.next and UIAid(item.next, "Audio") and item.firstChild and UIAid(item.firstChild, "TitleInfo")) ), None)
		except: targetButton =False
		if targetButton: targetButton.doAction()
		else: message(_tr('Звонок недоступен'))

	# Make a video call if it's a contact
	# @script(description=_("Press the video call button"), gesture="kb:shift+alt+V")
	@script(description=_("Нажать кнопку видео звонка"), gesture="kb:shift+alt+V")
	def script_videoCall(self, gesture):
		self.continuousChatReading=False
		targetButton = next((item for item in getElements() if item.role == Role.BUTTON and UIAid(item, "VideoCall")), None)
		if targetButton: targetButton.doAction()
		else: message(_tr('Видео звонок недоступен'))

	@script(description='Настройки прокси', gesture='kb:Shift+Alt+Q')
	def script_proxySettings(self, gesture):
		t=next((i for i in getElements() if UIAid(i, 'Proxy') and i.name=='Настройки прокси'), None)
		if t:
			t.doAction()

	@script(description=_("Нажать кнопку \"Мгновенный просмотр\" если она есть в текущем сообщении"), gesture="kb:ALT+Q")
	def script_instantView(self, gesture):
		self.continuousChatReading=False
		obj = api.getFocusObject()
		if not UIAid(obj, "Message_item"): return
		targetButton = next((item.next for item in obj.children if UIAid(item, "TextBlock") and item.next.lastChild and UIAid(item.next.lastChild, "Button")), None)
		if targetButton:
			targetButton.doAction()
			targetList = next((item for item in getElements() if item.role == Role.LIST and UIAid(item, "ScrollingHost")), None)
			if targetList:
				item = next((item for item in targetList.children if item.name != ""), None)
				if item: item.setFocus()
		else: message(_tr('Кнопка не найдена'))

	# End a call, decline call, or leave a voice chat
	# @script(description=_("Press \"Decline call\" button  if there is an incoming call, \"End call\" button if a call is in progress or leave voice chat if it is active."),
	# @script(description=_("Нажать на кнопку \"Отклонить вызов\" во время входящего звонка, кнопку \"Завершить вызов\" в процессе разговора, или покинуть голосовой чат если он активен., \"End call\" button if a call is in progress or leave voice chat if it is active."),
	# 		gesture="kb:ALT+N")
	def script_callCancellation(self, gesture):
		# This check concerns the situation when the user wants to leave the voice chat while in the voice chat window
		# The fourth check concerns the situation when an incoming call is received
		targetButton = next(
			(item for item in getElements()[1:]
			 if (UIAid(item, "Accept") and UIAid(item.previous, "Audio"))
			 or (UIAid(item, "Leave") and item.firstChild and item.firstChild.name == "\ue711")
			 or (UIAid(item.previous, "Audio") and item.firstChild and item.firstChild.name == "\ue711")),
			None)
		if targetButton:
			lastFocus = api.getFocusObject()
			message(targetButton.name)
			fixedDoAction(targetButton)
			lastFocus.setFocus()

	# Mute/unmute the microphone
	# @script(description=_("Press \"Mute/unmute microphone\" button"), gesture="kb:ALT+A")
	@script(description=_("Нажать кнопку \"Включить или выключить микрофон\""), gesture="kb:ALT+A")
	def script_microphone(self, gesture):
		obj = api.getFocusObject()
		targetButton = False
		isVoiceChat = False
		for item in getElements():
			# if UIAid(item, "Audio") and UIAid(item.previous, "Video") and UIAid(item.next, "Accept"):
			if UIAid(item, 'Mute') and item.name=='убрать звук':
				# голосовой звонок
				targetButton = item
				break
			elif UIAid(item, "Audio") and UIAid(item.next, "AudioInfo"):
				targetButton = item
				isVoiceChat = True
				break
		if targetButton:
			if isVoiceChat:
				targetButton.doAction()
				def spechState():
					if targetButton.next.name=='Вы в эфире':
						message(_tr('Вы в эфире'))
					else:
						message(_tr('Микрофон выключен'))
				thr = core.callLater(100, spechState)
			else:
			# голосовой звонок
				self.isSkipName+=1
				if State.PRESSED in targetButton.states:
					message(_tr('микрофон включен'))
					targetButton.doAction()
				else:
					targetButton.doAction()
					message(_tr('микрофон выключен'))
			obj.setFocus()

	# Turn off/on the camera
	# @script(description=_("Press \"Enable/disable camera\" button"), gesture="kb:ALT+V")
	@script(description=_("Нажать кнопку \"Включить или выключить камеру\""), gesture="kb:ALT+V")
	def script_video(self, gesture):
		obj = api.getFocusObject()
		targetButton = False
		isVoiceChat = False
		for item in getElements():
			if UIAid(item, "Video") and UIAid(item.next, "Audio") and UIAid(item.next.next, "Accept"):
				targetButton = item
				break
			elif UIAid(item, "Video") and UIAid(item.next, "VideoInfo"):
				targetButton = item
				isVoiceChat = True
				break
		if targetButton:
			if isVoiceChat:
				targetButton.doAction()
				obj.setFocus()
				def spechState():
					if targetButton.firstChild.name == "\ue964": message(_tr('Камера включена'))
					elif targetButton.firstChild.name == "\ue963": message(_tr('Камера выключена'))
				thr = core.callLater(100, spechState)
				return
			fixedDoAction(targetButton)
			obj.setFocus()
			def spechState(): message(targetButton.name)
			thr = core.callLater(100, spechState)

	# Move the focus to the message input field. If the focus is already in this field, then move it to the last element that had focus before this field
	@script(description=_("Переместить фокус в поле редактирования. Если фокус уже находится в поле редактирования, тогда, после нажатия горячей клавиши, фокус переместится туда, где был прежде"), gesture="kb:ALT+D")
	def script_moveFocusToTextMessage(self, gesture):
		self.continuousChatReading=False
		obj = api.getFocusObject()
		lastFocusObject = self.cache.get("last focus object")
		if not lastFocusObject or not UIAid(lastFocusObject , 'Message_item', 'TextField'):
			t=self.getMessagesElement()
			if t:
				lastFocusObject=t.lastChild
		# если фокус не в чате,то по этому жесту его ставим не в поле редактирования, а на сообщение
		if lastFocusObject and lastFocusObject.location and not (UIAid(obj, 'Message_item', 'btnVoiceMessage', 'ButtonAttach', 'ButtonStickers', 'btnSendMessage', 'btnEdit', 'Field')
				or obj.parent and UIAid(obj.parent, 'Message_item')
				or obj.role==Role.BUTTON and obj.parent and UIAid(obj.parent.parent, 'Messages')):
			lastFocusObject.setFocus()
			return
		targetButton = self.cache.get("message box")
		if not targetButton or not targetButton.location or not targetButton.location.width:
			targetButton = False
			for item in reversed(getElements()):
				if item.role == Role.EDITABLETEXT and UIAid(item, "TextField"):
					targetButton = item
					self.cache.save("message box", item)
					break
		if targetButton: targetButton.setFocus()
		elif UIAid(obj, 'Message_item'):
			message(_tr('Поле ввода сообщения не найдено'))
		elif lastFocusObject and lastFocusObject.location : lastFocusObject.setFocus()
		else:
			message(_tr("Нет открытого чата"))
			# message(_tr('Поле ввода сообщения не найдено'))

	# Press the "Attach media" button
	# @script(description=_("Press \"Attach file\" button"), gesture="kb:control+shift+A")
	@script(description=_("Нажать кнопку \"Прикрепить файл\""), gesture="kb:control+shift+A")
	def script_addFiles(self, gesture):
		self.continuousChatReading=False
		button = next((item for item in getElements() if UIAid(item, "ButtonAttach")), None)
		if button: button.doAction()
		else: message(_tr('Кнопка не найдена'))

	# Press the "New Conversation" button
	# @script(description=_("Press \"New conversation\" button"), gesture="kb:control+N")
	@script(description=_("Нажать кнопку \"Новая беседа\""), gesture="kb:control+N")
	def script_newConversation(self, gesture):
		self.continuousChatReading=False
		button = next((item for item in getElements() if UIAid(item, "ComposeButton")), None)
		if button: button.doAction()
		else: message(_tr('Кнопка не найдена'))

	@script(description=_('Нажать на кнопку "Дополнительные параметры":'), gesture="kb:ALT+O")
	def script_showMoreOptions(self, gesture):
		self.continuousChatReading=False
		t = next((i for i in getElements() if i.role == Role.BUTTON and UIAid(i, 'HeaderMore', "Options", "Menu", "Settings")), None)
		if t:
			t.doAction()
		else:
			message(_tr('Кнопка не найдена'))

	# Open settings
	@script(description=_('Открыть настройки'), gesture="kb:ALT+M")
	def script_openSettings(self, gesture):
		self.continuousChatReading=False
		t=next((i.lastChild for i in getElements() if UIAid(i, 'Navigation') and i.lastChild and i.lastChild.name==_tr('Настройки')), None)
		if t:
			t.doAction()
			tt=next((i for i in t.parent.parent.children if UIAid(i, 'ScrollingHost') and i.role==Role.PANE), None)
			if tt:
				sleep(0.1)
				ttt=next((i.firstChild for i in tt.children if UIAid(i, 'Accounts')), None)
				if ttt:
					ttt.setFocus()
				else:
					ttt=next((i for i in tt.children if UIAid(i, 'AddAccount')), None)
					if ttt:
						ttt.setFocus()
		else:
			# в настройках юниграма снят флажок use navigation bar, поэтому смена эккаунта в меню навигации
			t = next((i for i in getElements() if UIAid(i, "Photo") and i.role == Role.BUTTON and i.name=='Открыть меню навигации'), None)
			if t:
				t.doAction()
				sleep(0.2)
				send('DownArrow')

	@script(description=_("Открыть меню навигации"), gesture="kb:Shift+ALT+M")
	def script_showMenu(self, gesture):
		self.continuousChatReading=False
		t = next((i for i in getElements() if UIAid(i, "Photo") and i.role == Role.BUTTON and i.name=='Открыть меню навигации'), None)
		if t:
			t.doAction()
		else:
			message(_tr('Меню навигации отсутствует'))
			return
		# если снят флажок use navigation bar, то по этому жесту пробуем открыть настройки, которые находятся внутри меню навигации
		sleep(0.1)
		# api.getFocusObject()
		# if UIAid(api.getFocusObject().parent, 'NavigationViewList'):
			# pass
		api.processPendingEvents()
		f=api.getFocusObject()
		m=next((i for i in f.parent.children if i.name==_tr('Настройки')), None)
		if m:
			self.isSkipName+=2 
			m.doAction()
			t=next((i for i in getElements() if UIAid(i, 'ScrollingHost') and i.childCount>5), None)
			if t:
				tt=next((i.firstChild for i in t.children if UIAid(i, 'Navigation') and i.childCount and i.firstChild.childCount and i.firstChild.name==i.firstChild.firstChild.name), None)
				if tt:
					tt.setFocus()

	# Function to open the profile of the current chat
	# @script(description=_("Open current chat profile"), gesture="kb:ALT+SHIFT+P")
	@script(description=_("Открыть профиль текущего чата"), gesture="kb:ALT+SHIFT+P")
	def script_openProfile(self, gesture):
		self.continuousChatReading=False
		profile = self.cache.get("profile name")
		if not profile:
			# If the element was not cached, then we will try to find it in the window
			# profile = next((item for item in getElements() if item.role == Role.LINK and UIAid(item, "Profile")), None)
			# раньше было Role.LINK, потом стало Role.BUTTON
			profile = next((item for item in getElements() if item.role == Role.BUTTON and UIAid(item, "Profile")), None)
			if profile:
				# If we managed to find the element, then we cache it
				self.cache.save("profile name", profile)
		if profile and profile.location.width != 0:
			self.isOpenProfile = api.getFocusObject()
			profile.doAction()
		else:
			message(_tr('Нет открытого чата'))

	@script(gesture="kb:control+Shift+R")
	def script_switchBetweenVideoAndVoiceRecording(self, gesture):
		t=next((i for i in getElements() if UIAid(i, 'btnVoiceMessage') and not UIAid(i.next, 'ElapsedLabel')), None)
		if t:
			self.voiceToVideoRecordingModeWasJustSwitched=True
			t.setFocus()
			send('Space')


	@script(gesture="kb:control+R")
	def script_recordingVoiceMessage(self, gesture):
		self.continuousChatReading=False
		lastFocus = api.getFocusObject()
		if conf.get("noSoundsAtRecording"):
			self.isSkipName+=1
			gesture.send()
			return
		self.cancelRecordingSound=True
		obj = False
		lastFocus.setFocus()
		for item in reversed(getElements()):
			if item.role == Role.TOGGLEBUTTON and UIAid(item, "btnVoiceMessage"):
				obj = item
				break
			elif item.role == Role.BUTTON and UIAid(item,"btnSendMessage", "btnEdit"):
				message(_tr('Запись голосового сообщения невозможна, пока поле ввода не пусто'))
				return
		if not obj: return
		if obj.next and UIAid(obj.next, "ElapsedLabel"):
			# запись уже идет, это второе нажатие, нужно отправлять голосовое
			play("send_voice_message.wav")
		else:
			#  первое нажатие, старт записи
			if State.PRESSED in obj.states:
				message(_tr('Запись видео'))
				sleep(0.8)
				play("start_recording_voice_message.wav")
			else:
				play("start_recording_voice_message.wav")
		obj.doAction()
		lastFocus.setFocus()

	# Say which window we are in
	@script(description=_('Озвучить в каком мы окне: '), gesture="kb:ALT+F1")
	def script_whichWindowWeAreIn(self, gesture):
		i= getElements()[-1]
		if i.role==7 and UIAid(i, 'LeaveInfo'):
			message(_tr('Окно видеочата'))
		elif i.role==7 and i.name=='завершить':
			message(_tr('Окно звонка'))
		else:
			message(_tr('Основное окно'))
	
	@script(gesture='kb:Applications')
	def script_applicationKey(self, gesture):
		self.continuousChatReading=False
		self.applicationsKeyPressed = True
		gesture.send()

	# @script(gesture="kb:F5")
	def script_analiseMessage(self, gesture):
		def objRepr(obj):
			st = f'* Name:\n{obj.name}'
			st += f'\n* Role: {obj.role.name}'
			uid = getattr(obj, 'UIAAutomationId', 'No uid')
			st += f'; UIA id: {uid if uid else "uid is empty string"}'
			st += f'; Child count: {obj.childCount}\n'
			return st

		text = []
		title = 'Анализ объекта сообщения'
		obj = api.getFocusObject()
		ancestors = api.getFocusAncestors()
		text.append('Список предков:')
		for anc in ancestors:
			text.append(objRepr(anc))
		text.append('**Объект в фокусе:')
		text.append(objRepr(obj))
		text.append('**Дети объекта в фокусе:')
		for ch in obj.children:
			text.append(objRepr(ch))

		TextWindow('\n'.join(text), title, readOnly=True)
	@script(gesture='kb:Alt+B')
	def script_announceDownloadProgress(self, gesture):
		if getLastScriptRepeatCount() == 1 and self.downloadIndicatorFlag:
			self.downloadIndicatorFlag=False
			message('Озвучка прогресса остановлена')
			return
		message(self.downloadProgress)

	# @script(gesture="kb:F4")
	def script_justTesting(self, gesture):
		send('control+alt+c')
		bp()
		pass

	# @script(gesture="kb:Alt+Z")
	def script_sayChooseCount(self, gesture):
		message('вызовов чуза: '+str(self.chooseCount))
		message('ложных: '+str(self.chooseFalseCount))
		self.chooseCount=0
		self.chooseFalseCount=0

	# "Open with" menu item
	@script(description=_('Открыть с помощью: '), gesture="kb:ALT+X")
	def script_openWithMenuItem(self, gesture):
		self.activateOptionForMenu((menuIcons["open_with"]), "Messages")

	# "Copy Image" menu item
	@script(description=_('Копировать изображение в сообщении: '), gesture="kb:ALT+R")
	def script_CopyImageMenuItem(self, gesture):
		def isPhoto(f):
			return UIAid(f, 'Message_item') and ( '\r\nФотография, ' in f.originalName or '\r\n. Фотография, ' in f.originalName or f.originalName.startswith('Фотография, ') or f.originalName.startswith('Не прочитано. Фотография, '))
		# проверяем загружена ли фотография
		t=api.getFocusObject()
		if UIAid(t, 'Button') and isPhoto(t.parent):
			# значит в фокусе сама кнопка фотографии
			if t.value!='100%':
				beep(220, 30)
		if isPhoto(t):
			# значит в фокусе сообщение с фотографией, ищем кнопку фотографии в нём
			tt=next((i for i in t.children if UIAid(i, 'Button') and i.value.endswith('%')), None)
			if not (tt and tt.value=='100%'):
				beep(220, 30)
		self.activateOptionForMenu((menuIcons["copy_image"]), "Messages")

	@script(gesture="kb:ALT+SHIFT+O")
	def script_goToAdminsButton(self, gesture):
			t=next((i for i in getElements() if i.role==Role.PANE and UIAid(i, 'ScrollingHost') and hasattr(i, 'previous') and UIAid(i.previous, 'DetailHeaderPresenter')), None)
			if t:
				tB=next((i for i in t.children if i.role==Role.BUTTON and UIAid(i, 'Edit') and i.name==_tr('Изменить')), None)
				if tB:
					tB.doAction()
					t1=next((i for i in getElements() if UIAid(i, 'ChatFolders', 'ChatFoldersSide')), None)
					if t1:
						t2=next((i.next for i in t1.parent.children if i.name==_tr('Готово') and i.role==Role.BUTTON), None)
						if t2:
							tB2=next((i for i in t2.children if UIAid(i, 'Admins')), None)
							if tB2:
								tB2.setFocus()

	# Toggle message header at the end
	@script(description=_("Переключить озвучку заголовка в начале или в конце сообщения. "), gestures=["kb:ALT+Х", "kb:ALT+["])
	def script_toggleMessageHeaderAtTheEnd(self, gesture):
		self.continuousChatReading=False
		x = not conf.get('messageHeaderAtTheEnd')
		conf.set('messageHeaderAtTheEnd', x)
		if x:
			message(_tr('Озвучивать заголовок в конце сообщения'))
		else:
			message(_tr('Озвучивать заголовок в начале сообщения'))

	# Go to pinned messages
	@script(description=_("Открыть список закрепленных сообщений."), gestures=["kb:ALT+Ъ", "kb:ALT+]"])
	def script_gotoPinnedMessages(self, gesture):
		self.continuousChatReading=False
		t = next((i.lastChild for i in getElements() if UIAid(i, 'PinnedMessage') and hasattr(i, 'lastChild') and UIAid(i.lastChild, 'ListButton')), None)
		if not t:
			t=next((i for i in getElements() if UIAid(i, 'PinnedMessage')), None)
		if t:
			t.doAction()
			message(_tr('Закрепленные'))
			sleep(0.3)
			m=next((i.lastChild.firstChild for i in getElements() if i.role==Role.LIST and UIAid(i, 'Messages') and i.lastChild), None)
			if m:
				m.setFocus()
		else:
			message(_tr('Кнопка не найдена'))

	@script(gesture="kb:CONTROL+P")
	def script_pauseVoiceRecording(self, gesture):
		self.continuousChatReading=False
		if conf.get("noSoundsAtRecording"):
			gesture.send()
		# Перехватываем жест Control+P, чтобы запретить паузу. Потому что надежно озвучить постановку на паузу невозможно, так как gesture.send() работает не надежно
		return

	@script(description=_("Переключение в режим выбора"), gesture="kb:control+space")
	def script_selectMessageOrChat(self, gesture):
		self.continuousChatReading = False
		o=api.getFocusObject()
		here = 'ChatsList' if UIAid(o.parent, 'ChatsList') else 'Messages'
		self.activateOptionForMenu((menuIcons["select"]), here)

	@script(description=_("Переслать сообщение"), gesture="kb:ALT+F")
	def script_forwardMessage(self, gesture):
		# если уже открыт список чатов и выбран чат-адресат, то открываем меню с дополнительными опциями "Скрыть имя отправителя" и т.п.
		t1=next((i for i in getElements() if i.role==Role.DIALOG and i.name in ('Всплывающее окно', 'Popup')), None)
		if t1:
			t2=next((i for i in t1.children if UIAid(i, 'Send') and i.role==Role.BUTTON), None)
			if t2:
				t2.setFocus()
				send('Applications')
				return
		# форвард сообщения
		self.activateOptionForMenu((menuIcons["forward"]), "Messages")

	# @script(description=_("Mark a chat as read"), gesture="kb:ALT+shift+R")
	@script(description=_("Отметить чат как прочитанный"), gesture="kb:ALT+shift+R")
	def script_readMessage(self, gesture):
		global chatToSetFocus
		f=api.getFocusObject()
		try:
			# сохраняем чат, куда поставить фокус после отметки данного чата прочитанным
			if UIAid(f.parent.previous, 'ChatFolders') or UIAid(f.parent.next, 'ChatsList') and f.parent.previous.name==_tr('Дополнительные параметры') or UIAid(f.parent, 'ChatsList') and UIAid(f.parent.previous, 'Proxy'):
				chatToSetFocus = f.next if f.next else f.previous
		except: pass
		self.activateOptionForMenu((menuIcons["read"], menuIcons["unread"]), "ChatsList")
		# queueHandler.queueFunction(queueHandler.eventQueue, self.script_toChatList, None)

	# @script(description=_("Save file as..."))
	@script(description=_("Сохранить файл как..."))
	def script_saveFile(self, gesture):
		self.activateOptionForMenu((menuIcons["save_as"]), "Messages")
		self.isSkipName+=1

	# @script(description=_("Pin a message or chat"))
	@script(description=_("Закрепить сообщение или чат"))
	def script_attach(self, gesture):
		self.activateOptionForMenu((menuIcons["attach"], menuIcons["unpin"]))

	@script(gesture='kb:Escape')
	def script_actionEscapeKey(self, gesture):
		def pauseVoiceMessageOrMusic():
			# запускать из второго потока, чтобы не вызывало задержки, нажатие на паузу в плеере, если есть
			if conf.get('pausePlaybackOnEscape'):
				t = next((i for i in getElements() if i.role == Role.BUTTON and i.name=='Пауза' and UIAid(i, "PlaybackButton")), None)
				if t:
					f=api.getFocusObject()
					t.doAction()
					f.setFocus()

		global forwardingCanceled
		if self.scrollMessages:
			# в процессе автоматического скроллинга сообщений останавливаем скроллинг, но из чата не выходим
			self.scrollMessages=False
			return
		if self.continuousChatReading or self._readingStoppedOnEscape is gesture:
			# в режиме непрерывного чтения чата только отключаем режим, а из чата не выходим
			self._readingStoppedOnEscape = False
			self._stopContinuousReading()
			return
		obj=api.getFocusObject()
		nav=api.getNavigatorObject()
		try:
			if obj.parent.role==Role.GROUPING and obj.parent.name.startswith('Отправить ') or obj.parent.parent.role==Role.GROUPING and obj.parent.parent.name.startswith('Отправить ') or obj.parent.parent.parent.role==Role.GROUPING and obj.parent.parent.parent.name.startswith('Отправить '):
				# значит закрываем окно отправки файла, сбрасываем флаг
				self.uploadingFile=False
				gesture.send()
				return
		except: pass
		if conf.get('stayInFolderOnEscape') and obj.role==Role.LISTITEM and UIAid(obj.parent, 'ChatsList'):
			# значит фокус в списке чатов, если нет открытого чата, не посылаем искейп, чтобы не выйти из текущей папки в папку Все
			t=next((i for i in getElements() if UIAid(i, 'Profile', 'Messages')), None)
			if t:
				threading.Thread(target=pauseVoiceMessageOrMusic).start()
				gesture.send()
			return
		if UIAid(obj, 'TextField'):
			# ВАЖНО: obj.previous может быть None (например, поле ввода — первый элемент),
			# и тогда цепочка obj.previous.previous падала с AttributeError на каждом Escape.
			prev = obj.previous
			prev2 = prev.previous if prev is not None else None
			if prev is not None and UIAid(prev, 'ComposerHeaderCancel'):
				t = prev
			elif prev2 is not None and UIAid(prev2, 'ComposerHeaderCancel'):
				t = prev2
			else: t=False
			if t:
				if obj==nav:
					# отправляем жест Ctrl+A для выделения текста в поле редактирования
					KeyboardInputGesture({(17, False)}, 65, 0, False).send()
					send('Delete')
					t.doAction()
					self.script_moveFocusToTextMessage(None)
					return
				else:
					# Значит Escape был нажат при открытом окне смайликов, в этом случае надо просто закрыть окно смайликов, отправив Escape, и фокус оставить в поле редактирования. 
					# Но при этом навигатор почему-то остаётся равным смайлику, поэтому возвращаем принудительно его к фокусу, чтобы следующий Escape, отменяющий ответ или редактирование, отправил фокус к сообщению.
					gesture.send()
					api.setNavigatorObject(obj)
					return
			else:
				# значит это не ответ и не редактирование
				threading.Thread(target=pauseVoiceMessageOrMusic).start()
				gesture.send()
				return
		elif obj.role==Role.LISTITEM and UIAid(obj.parent, 'ChatsPanel', 'ForumList') and obj.parent.parent.role==Role.DIALOG or obj.role==Role.BUTTON and UIAid(obj, 'Send') and obj.parent.role==Role.DIALOG and obj.parent.name=='Всплывающее окно':
			forwardingCanceled=True
			gesture.send()
			return
		elif UIAid(obj, 'Field'):
			# если чат открыт в новом окне, а фокус в поле поиска сообщений, то по Escape окно поиска не закрывается в самом юниграме, поэтому надо нажать на кнопку Закрыть поиск
			t=next((i for i in reversed(obj.parent.children) if i.role==Role.BUTTON and i.name=='Закрыть поиск'), None)
			if t:
				t.doAction()
				return

		threading.Thread(target=pauseVoiceMessageOrMusic).start()
		gesture.send()
		deleteDialogWindow = obj.name in (_tr('Удалить'), _tr('Отмена')) and UIAid(obj, 'PrimaryButton', 'SecondaryButton') and obj.parent.role==Role.DIALOG and obj.parent.name.startswith(f'{_tr("Удалить")} ') and _tr('сообщени') in obj.parent.name
		if UIAid(obj.parent, 'ScrollingHost') and obj.parent.next and UIAid(obj.parent.next, 'ChatsList') and obj.parent.previous and obj.parent.previous.name==_tr('Дополнительные параметры'):
			# значит закрывается список тем суперчата, пробуем поставить фокус на суперчат
			self.lastEnteredChat.setFocus()
			return
		if deleteDialogWindow:
			# возвращаем фокус на сообщение, в котором была  нажата Delete
			lastFocusObject = self.cache.get("last focus object")
			if lastFocusObject and lastFocusObject.location:
				lastFocusObject.setFocus()
		f=api.getFocusObject()
		if isItemInSettingsPanel(f) or isSettingsPanel(f.parent):
			# если выход из настроек, то фокус в список чатов, а если из конкретного пункта настроек, то в настройки,  а то просто молчит
			self.script_toChatList(None)
			return

	@script(description=_("Скопировать данные для трансляции в буфер обмена"), gesture="kb:ALT+shift+L")
	def script_copyDataForBroadcast(self, gesture):
		self.continuousChatReading=False
		dialog = next((item for item in getElements() if item.role == Role.DIALOG), None)
		if not dialog:
			message(_tr('Окно трансляции не найдено'))
			return False
		data_area = next((item for item in dialog.children if item.role == Role.PANE and UIAid(item, "ContentScrollViewer")), None)
		if not data_area:
			message(_tr('Окно трансляции не найдено'))
			return False
		url = next((item for item in data_area.children if UIAid(item, "Presenter")), None)
		key = url.next.next
		result_message = f"{url.previous.name}: {url.name}\n{key.previous.name}: {key.name}"
		api.copyToClip(result_message.strip())
		text_message = _tr("%url and %key copied to clipboard")
		text_message = text_message.replace("%url", url.previous.name)
		text_message = text_message.replace("%key", key.previous.name)
		message(text_message)

	def rewindVoiceMessage(self, direction):
		self.continuousChatReading=False
		obj = api.getFocusObject()
		slider: UIA = next((i for i in getElements() if UIAid(i, 'Slider') and i.name=='Seek'), None)
		if slider:
			self.script_pauseVoiceMessage(None)
			slider.setFocus()
			KeyboardInputGesture.fromName(direction).send()
			self.script_pauseVoiceMessage(None)
			obj.setFocus()

	# @script(description=_("Fast forward a voice message"), gesture="kb:control+ALT+rightArrow")
	@script(description=_("Перемотать голосовое сообщение вперёд"), gesture="kb:control+ALT+rightArrow")
	def script_rewindVoiceMessageForward(self, gesture):
		self.continuousChatReading=False
		self.rewindVoiceMessage("rightArrow")

	# @script(description=_("Rewind voice message"), gesture="kb:control+ALT+leftArrow")
	@script(description=_("Перемотать голосовое сообщение назад"), gesture="kb:control+ALT+leftArrow")
	def script_rewindVoiceMessageBack(self, gesture):
		self.continuousChatReading=False
		self.rewindVoiceMessage("leftArrow")

	# Converting voice messages to text
	# @script(description=_("Convert voice message to text"), gesture=None)
	@script(description=_("Преобразовать голосовое сообщение в текст"), gesture=None)
	def script_recognizeVoiceMessage(self, gesture):
		self.continuousChatReading=False
		obj = api.getFocusObject()
		button = next((item for item in obj.children if UIAid(item, "Recognize")), None)
		if button:
			if State.PRESSED in button.states or button.next and UIAid(button.next, "RecognizedText"):
				if UIAid(button.next, "RecognizedText") and button.next.name: 
					message(_tr('Это сообщение уже преобразовано в текст'))
				elif UIAid(button.next, "RecognizedText") and button.next.name == "":
					message(_tr('Уже идёт преобразование этого голосового сообщения'))
				return
			button.doAction()
			obj.setFocus()
			try: playWaveFile(baseDir+"RecognitionStart.wav")
			except: message(_tr('Преобразование начато'))
			self.waitingForRecognition(button)
		else: message(_tr('Кнопка не найдена'))

	# @script(description=_("Enable automatic reading of new messages in the current chat"), gesture="kb:ALT+L")
	@script(description=_("Включить автоматическое чтение новых сообщений в текущем чате"), gesture="kb:ALT+L")
	def script_toggleLiveChat(self, gesture):
		self.continuousChatReading=False
		if Chat_update.toggle(self): message(_tr('Автоматическое чтение сообщений включено'))
		else: message(_tr('Автоматическое чтение новых сообщений выключено'))
	
	# Show gestures help
	@script(description=_("Показать справку по жестам."), gesture="kb:ALT+H")
	def script_help(self, gesture):
		self.continuousChatReading=False
		doc_filename = 'readme.md'
		addonObj = addonHandler.getCodeAddon()
		doc_fullpath = addonObj.getDocFilePath(doc_filename)
		if not doc_fullpath:
			doc_fullpath = os.path.join(addonObj.path, r'doc\ru', doc_filename)
			log.info(f'path: {doc_fullpath}')
		if not os.path.isfile(doc_fullpath):
			message(_tr('Отсутствует файл справки'))
			return
		with open(doc_fullpath, "r", encoding="utf-8") as file:
			text = file.read()
		blocks = text.split("\n\n")
		count_rows = [len(item.split("\n")) for item in blocks]
		index = count_rows.index(max(count_rows))
		text = blocks[index]
		text = text.replace("* ", "")
		text = text.replace("## ", "")
		# TextWindow(text.strip(), _("List of shortcuts"), readOnly=True)
		TextWindow(text.strip(), _("Список сочетаний клавиш"), readOnly=True)

	# Start continuous reading
	@script(description=_("Непрерывное чтение. "), gestures=['kb(desktop):NVDA+downArrow', 'kb(laptop):NVDA+A'])
	def script_startContinuousReading(self, gesture):
		self._stopContinuousReading()
		self._readingStoppedOnEscape = False
		if not self._readingInputRegistered:
			sayAll.SayAllHandler.readText(sayAll.CURSOR.CARET, startedFromScript=True)
			return
		f=api.getFocusObject()
		articleList = getInstantViewList(f)
		if articleList is not None and f.appModule is self:
			self._readingSession = object()
			self.continuousChatReading = True
			self._articleReading = state = {
				'list': articleList, 'session': self._readingSession, 'synth': synthDriverHandler.getSynth()}
			self._articleSpeak(state, f)
			return
		d = self._isContinuousReadingFocus(f)
		if d:
			# стартуем непрерывное чтение
			self._readingSession = session = object()
			send('UpArrow')
			sleep(0.1)
			if self._readingSession is not session or not self._isContinuousReadingFocus(api.getFocusObject()):
				return
			self.continuousChatReading=True
			send('DownArrow')
		else:
			# во всех остальных случаях выполняем штатное действие NVDA. gesture.send() тут не работает, включается Capslock, поэтому так
			sayAll.SayAllHandler.readText(sayAll.CURSOR.CARET, startedFromScript=True)

	@script(description=_("Открыть текст сообщения, описание чата или статистику канала в текстовом окне: "), gesture="kb:Alt+C")
	def script_openTextInWidow(self, gesture):
		self.continuousChatReading=False
		f=api.getFocusObject()
		try:
			if UIAid(f, "Message_item"):
				txt=''
				for i in f.children:
					if UIAid(i,'TextBlock'):
						txt = txt+i.name+'\n'
				if not txt:
					txt=next((i.name for i in f.children if UIAid(i, "Message", "Question")), None)
				if txt:
					txt=txt.strip().replace("‍", "")
					TextWindow(txt, _tr('Текст сообщения'), readOnly=False)
					return
			# обрабатываем текст в телеграфе, если есть
			try:
				f=next(
					(i.lastChild.firstChild.next for i in getElements() if i.role==Role.TABCONTROL and UIAid(i, "Navigation")
						and i.lastChild and UIAid(i.lastChild, "ScrollingHost") and i.lastChild.firstChild
						and i.lastChild.firstChild.next and i.lastChild.firstChild.next.firstChild and i.lastChild.firstChild.next.firstChild.role==Role.STATICTEXT
						and i.lastChild.firstChild.next.name==i.lastChild.firstChild.next.firstChild.name
						), None)
			except: f=None
			txt=""
			while f and f.next:
				if f.name and f.childCount==1 and f.name==f.firstChild.name:
					txt=txt+f.name
				f=f.next
			if txt:
				TextWindow(txt, _tr('Текст статьи'), readOnly=False)
				return
		except: pass

		# показатьь текст описания канала, чата или бота
		t=next((i for i in getElements() if UIAid(i, 'BackButton')), None)
		if t and hasattr(t, 'previous') and UIAid(t.previous, 'ScrollingHost'): t=t.previous
		if t:
			s=next((i for i in t.children if UIAid(i, 'Description') and i.role==Role.BUTTON), None)
			if s and s.value:
				TextWindow(s.value, s.name, readOnly=False)
				return
		#  прочитать объяснение викторины
		try:
			s=next((i for i in getElements() if i.role==Role.WINDOW and i.name in ('Popup', 'Всплывающее окно') and hasattr(i, 'next') and i.next and i.next.role==Role.PROGRESSBAR and UIAid(i.next, 'State')), None)
			if s:
				s1=next((i for i in s.children if i.role==Role.GROUPING and UIAid(i, 'ContentRootGrid')), None)
				if s1:
					message(s1.firstChild.firstChild.name)
					return
		except: pass
		# Показать статистику канала в текстовом окне
		try:
			f=api.getFocusObject()
			if not UIAid(f, 'Message_item', 'TextField', 'ButtonAttach', 'ButtonStickers', 'btnVoiceMessage'):
				# t=next((i.next for i in getElements() if i.name=='Дополнительные параметры' and UIAid(i.next, 'ScrollingHost') and UIAid(i.next.next, 'SearchField')), None)
				t=searchTree(api.getForegroundObject(), name=_tr('Поделились непублично'), role=Role.STATICTEXT)
				if t:
					s=''
					for i in t.parent.children:
						s+=i.name+'\n'
					TextWindow(s, _tr('Статистика'), readOnly=False)
					return
		except: pass
		message(_tr('Текст не найден'))

	# Go to next reaction
	@script(description=_("Перейти к следующей реакции"), gestures=["kb:ALT+Б", "kb:ALT+,"])
	def script_goToNextReaction(self, gesture):
		self.continuousChatReading=False
		try:
			t=next((i for i in getElements() if UIAid(i, "ReactionsButton") and i.role==Role.BUTTON), None)
			if t:
				t.doAction()
			else:
				message(_tr('Нет следующей реакции'))
		except: pass

	# Go to next mention
	@script(description=_("Перейти к следующему упоминанию"), gestures=["kb:ALT+Ю", "kb:ALT+."])
	def script_goToNextMention(self, gesture):
		self.continuousChatReading=False
		try:
			t=next((i for i in getElements() if UIAid(i, "MentionsButton") and i.role==Role.BUTTON), None)
			if t:
				t.doAction()
			else:
				message(_tr('Нет следующего упоминания'))
		except: pass

	pauseFlag=False
	@script(description=_("Озвучка времени публикации сообщения и количества реакций"), gesture="kb:ALT+W")
	def script_sayMessageTail(self, gesture):
		self.continuousChatReading=False
		def sayFromAnotherThreadAfterPause():
			# берем значение из настроек параметра NVDA для паузы между нажатиями при двойном нажатии
			t = config.conf["keyboard"]["multiPressTimeout"]
			# если у кого-то этот параметр маленький, то таймаут берем чуть меньше его, у кого нормальный, достаточно 0.3, если взять больше, будет большая задержка перед объявлением реакций, если меньше, иногда будет протекать звук от Получено
			timeOut = min(0.3, t/1000-0.01)
			startTime=time.time()
			# ВАЖНО: раньше здесь был активный цикл `while ...: pass`, который всё время
			# ожидания загружал ядро на 100%. Теперь просто спим короткими отрезками.
			while time.time()-startTime < timeOut and self.pauseFlag:
				sleep(0.01)
			if self.pauseFlag:
				# озвучиваем только время, а прочисло просмотров и реакций по двойному нажатию
				s=splitByTimestamp(self.messageTailString)[0]
				queueHandler.queueFunction(queueHandler.eventQueue, message, s)
			self.pauseFlag=False

		def splitByTimestamp(s):
			pattern = re.compile(r'(Получено в \d{1,2}:\d{2}|Отправлено в \d{1,2}:\d{2}|Received at \d{1,2}:\d{2}|Sent at \d{1,2}:\d{2})')
			match = pattern.search(s)
			if not match:
				return (s, '')
			endIndex = match.end()
			# Пропускаем один символ   после времени (точку), если он есть
			tailStart = endIndex + 1 if endIndex < len(s) else endIndex
			return (s[:endIndex], s[tailStart:])

		if getLastScriptRepeatCount() == 2:
			# При тройном нажатии объявить было ли сообщение изменено
			cancelSpeech()
			o=api.getFocusObject()
			if UIAid(o, 'Message_item'):
				t= next((i for i in o.children if UIAid(i, 'Label')), None)
				if t and _tr('зменено') in t.name:
					message(_tr('Изменено'))
				else:
					message(_tr('Без изменений'))
			return

		if getLastScriptRepeatCount() == 1:
			# сбрасываем флаг для второго потока, где идет ожидание перед озвучкой времени сообщения, чтобы при двойном нажатии не протекало начало фразы Получено в
			self.pauseFlag=False
			cancelSpeech()
			f=api.getFocusObject()
			if UIAid(f, 'Message_item'):
				s=splitByTimestamp(self.messageTailString)[1]
				if not s:
					s='Нет реакций'
				message(s)
				return

		f=api.getFocusObject()
		# озвучка даты и времени ппубликации файла в списке файлов в профиле чата
		try:
			if (f.parent.previous.name=='Закрыть поиск' or UIAid(f.parent.previous, 'SearchButton')) and UIAid(f.parent.next, 'VerticalScrollBar'):			
				lcp=f.lastChild.previous
				if f.role==Role.LISTITEM and f.childCount>3 and UIAid(lcp, 'Subtitle') and lcp.name[0].isdigit() and lcp.name[-1].isdigit() and ' — ' in lcp.name:
					i=lcp.name.find(' — ')
					message(lcp.name[i+3:])
					return
		except: pass

		# проверяем где стоит фокус, чтобы не произносилось, когда не надо
		if (
				UIAid(f, "Message_item")
				or UIAid(f.parent, "ChatsList") and (
					f.name.startswith(chatAliases.get(f.children[1].name))
					or f.name.startswith(_tr('выбрано')+". "+chatAliases.get(f.children[1].name))
				)
				or UIAid(api.getNavigatorObject().parent,'ListAutocomplete') 
				or (
						UIAid(f.parent, 'ScrollingHost') and f.parent.parent.role==Role.DIALOG
						and _tr("сообщени") in f.parent.parent.name
						and bool(reStartsWithDigit.match(f.parent.parent.name))
				)
		):
			# запускаем озвучку в другом потоке после паузы, чтобы не протекало начало фразы при двойном нажатии
			self.pauseFlag=True
			threading.Thread(target=sayFromAnotherThreadAfterPause, daemon=True).start()
			return

		# время отложенного сообщения объявлять даже при неотмеченном флажке
		if UIAid(f, "Message_item"):
			e = getElements()
			p=next((i for i in e if UIAid(i, "Profile") and i.name==_tr('Отложенная отправка')), None)
			if p:
				for i in f.children:
					if UIAid(i, "Label"):
						message(i.name)
						return

	@script(description=_("Перейти к списку с результатами поиска"), gesture="kb:ALT+I")
	def script_goToListSearchResults(self, gesture):
		# t=next((i for i in getElements() if UIAid(i, 'Field') and i.name=='Поиск сообщений и тегов'), None)
		t=next((i for i in getElements() if UIAid(i, 'Field') ), None)
		if t:
			n=api.getNavigatorObject()
			if UIAid(n.parent, 'ListAutocomplete') or n==t:
				# значит фокус либо уже в списке результатов поиска, либо в строке поиска, поэтому озвучиваем количество результатов и выходим
				r=next((i for i in getElements() if i.role==Role.STATICTEXT and '/' in i.name), None)
				if r:
					i=r.name.find('/')
					message('Найдено сообщений: '+r.name[i+1:])
					return
			if t.next.role==Role.STATICTEXT:
				# значит есть результаты поиска
				# ставим фокус в строку поиска и посылаем стрелку вниз, чтобы перейти в список результатов поиска
				t.setFocus()
				send('downArrow')
			else:
				message('Ничего не найдено')
		else:
			message('Нет окна поиска')

	# Toggle the auto-translation mode (only for Telegram premium)
	@script(description=_("Переключение режима автоперевода (только  для Telegram premium)"), gesture="kb:ALT+G")
	def script_pressAutotranslationButton(self, gesture):
		self.continuousChatReading=False
		try:
			# buttonNames=('Перевести на русский', "Показать оригинал")
			saveFocus=api.getFocusObject()
			item=next((i for i in getElements() if i.role==Role.BUTTON and UIAid(i, 'Translate')), None)
			if item:
				message(item.name)
				item.doAction()
			else:
				message(_tr('Кнопка не найдена'))
			saveFocus.setFocus()
		except: pass

	# @script(description=_("Go to the next search result"), gesture="kb:ALT+K")
	@script(description=_("Перейти к следующему результату поиска"), gesture="kb:ALT+K")
	def script_goToNextSearchResult(self, gesture):
		self.continuousChatReading=False
		obj = api.getFocusObject()
		btn = next((element for element in getElements()
			if UIAid(element, "SearchPrevious")and element.role == Role.BUTTON), None)
		if btn and State.FOCUSABLE in btn.states: btn.doAction()
		elif btn: message(_tr('Следующий результат поиска отсутствует'))
		else: message(_tr('Кнопка не найдена'))
	
	# @script(description=_("Go to the previous search result"), gesture="kb:ALT+J")
	@script(description=_("Перейти к предыдущему результату поиска"), gesture="kb:ALT+J")
	def script_goToPreviousSearchResult(self, gesture):
		self.continuousChatReading=False
		obj = api.getFocusObject()
		btn = next((element for element in getElements()
			if UIAid(element, "SearchNext") and element.role == Role.BUTTON), None)
		if btn and State.FOCUSABLE in btn.states: btn.doAction()
		elif btn: message(_tr('Предыдущий результат поиска отсутствует'))
		else: message(_tr('Кнопка не найдена'))

	@script(description='Переключить режим заголовки без смайлов. ', gestures=['kb:Control+`', 'kb:Control+Ё'])
	def script_utterHeadersWithoutSmiles(self, gesture):
		self.continuousChatReading=False

		x = not conf.get('headersWithoutSmiles')
		conf.set('headersWithoutSmiles', x)
		if x:
			conf.set('messagesWithoutSmiles', False)
			message(_tr('Включен режим заголовки без смайлов'))
		else:
			message(_tr('Режим заголовки без смайлов отключен'))
		return 

	# utter message without smiles
	@script(description=_('Озвучить текст сообщения без смайликов. '), gestures=['kb:Alt+`', 'kb:Alt+Ё'])
	def script_utterMessageWithoutSmiles(self, gesture):
		self.continuousChatReading=False
		if getLastScriptRepeatCount() == 1:
			x = not conf.get('messagesWithoutSmiles')
			conf.set('messagesWithoutSmiles', x)
			if x:
				message(_tr('Включен режим сообщения без смайлов'))
			else:
				message(_tr('Режим сообщения без смайлов отключен'))
			return 

		obj=api.getFocusObject()
		if  UIAid(obj, "Message_item"):
			sleep(0.1)
			txt=next((i.name for i in obj.children if UIAid(i, "TextBlock", "Message", "Question")), None)
			if txt:
				txt=cleanStringFromSmiles(txt)
				if txt:
					message(txt)

	@script(description='Копировать сообщение или, если фокус на ссылке, ссылку. ', gesture='kb:Shift+Control+C')
	def script_copyMessageOrLink(self, gesture):
		obj=api.getFocusObject()

		if obj.role == Role.LINK and obj.parent and UIAid(obj.parent, "TextBlock"):
			textToCopy = obj.name
			if textToCopy:
				api.copyToClip(textToCopy.strip())
				message('Ссылка скопирована')
			else:
				message('Нет текста для копирования')
			return

		if UIAid(obj, 'Message_item'):
			i=obj.name.rfind('\r\n')
			s = obj.name[i+2:] if i!=-1 else obj.name
			api.copyToClip(s)
			message('скопировано')
		else:
			gesture.send()

	def playDownloadProgressIndication(self, x, direction='download'):
		# на всякий случай останавливаем возможный поток другой загрузки - сбрасываем флаг и ждем секунду
		self.downloadIndicatorFlag=False
		sleep(0.3)
		initialChat=next((i.name for i in getElements() if UIAid(i, 'Profile')), None)
		chat=initialChat
		self.downloadIndicatorFlag=True
		self.downloadProgress='0%'
		try:
			while self.downloadIndicatorFlag and x.value.endswith('%') and chat==initialChat:
				if x.value!=self.downloadProgress:
					self.downloadProgress=x.value
					# if conf.get('playDownloadProgress'):
					if config.conf["presentation"]["progressBarUpdates"]["progressBarOutputMode"] in ('beep', 'both'):
						val=int(x.value[:-1])
						# определяем направление звука: скачивание слева направо, upload справа налево
						l=val if direction=='upload' else 100-val
						r=100-l
						beep(220*2**(val/25), 20, left=l, right=r)
				# проверяем, что находимся в том же чате, заодно происходит задержка между сигналами
				chat=next((i.name for i in getElements() if UIAid(i, 'Profile')), None)
				sleep(0.1)
				if self.downloadProgress=='100%':
					# if conf.get('playDownloadProgress'):
					if config.conf["presentation"]["progressBarUpdates"]["progressBarOutputMode"] in ('beep', 'both'):
						beep(150, 150)
					break
		except: pass
		self.downloadProgress=''
		self.downloadIndicatorFlag=False
		return

# конец файла