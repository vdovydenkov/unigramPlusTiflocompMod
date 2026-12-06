	# -*- coding: utf-8 -*-
import os

import addonHandler
import api
import appModuleHandler
from controlTypes import Role
import globalPluginHandler
import globalVars
import gui
from gui import guiHelper, nvdaControls
from gui.settingsDialogs import SettingsPanel
from scriptHandler import script
from tones import beep
import wx
import winUser
from ui import message
from logHandler import log
from appModules.commonUtils import UIAid, send, searchByCondition
from appModules.cnf import conf, listLanguages, lang
from appModules.unigram import AppModule, _tr

APP_NAME = "telegram"
addonHandler.initTranslation()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	scriptCategory = "UnigramPlusTiflocompMod"

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		if UnigramPlusSettings not in gui.settingsDialogs.NVDASettingsDialog.categoryClasses:
			gui.settingsDialogs.NVDASettingsDialog.categoryClasses.append(UnigramPlusSettings)
		# Check if the user folder contains a temporary add-on file, if so, then delete it
		fp = os.path.join(globalVars.appArgs.configPath, "unigramplus.nvda-addon")
		try:
			if os.path.exists(fp): os.remove(fp)
		except OSError:
			log.debugWarning("UnigramPlus: не удалось удалить временный файл", exc_info=True)

	def terminate(self):
		# убираем панель настроек, иначе при перезагрузке плагина в настройках NVDA появляются дубликаты
		try:
			cats = gui.settingsDialogs.NVDASettingsDialog.categoryClasses
			if UnigramPlusSettings in cats:
				cats.remove(UnigramPlusSettings)
		except Exception:
			log.debugWarning("UnigramPlus: не удалось убрать панель настроек", exc_info=True)
		super().terminate()

	# иногда при переключении окон, особенно если запустить новое приложение и затем переключиться на окно юниграма,
	# фокус падает в мёртвую зону и не виден в AppModule. Поэтому обрабатываем тут.
	def event_gainFocus(self, obj, nextHandler):
		try:
			if obj.name == 'Unigram' and obj.role == Role.PANE and obj.appModule.appName == 'applicationframehost':
				# отпускаем клавиши-модификаторы и переводим фокус в нормальное место
				send('tab')
				send('shift+tab')
		except Exception:
			log.debugWarning("UnigramPlus: не удалось переставить фокус", exc_info=True)
		nextHandler()

	# Open UnigramPlusTiflocompMod settings dialog
	@script(description=_("Открыть настройки UnigramPlusTiflocompMod."), gesture="kb:NVDA+ALT+U")
	def script_open_settings_dialog(self, gesture, arg = False):
		if hasattr(gui.mainFrame, 'popupSettingsDialog'):
			wx.CallAfter(gui.mainFrame.popupSettingsDialog, gui.settingsDialogs.NVDASettingsDialog, UnigramPlusSettings)
		else:
			wx.CallAfter(gui.mainFrame._popupSettingsDialog, gui.settingsDialogs.NVDASettingsDialog, UnigramPlusSettings)

	# Call answer
	# @script(description=_("Accept call"), gesture="kb:ALT+Y")
	@script(description=_("Принять звонок"), gesture="kb:ALT+Y")
	def script_answeringCall(self, gesture):
		gesture.send()
		desctop = api.getDesktopObject()
		# notification = next((item.firstChild.firstChild for item in desctop.children if item.firstChild and hasattr(item.firstChild, "UIAAutomationId") and item.firstChild.UIAAutomationId == "PriorityToastView"), False)
		notification = next((item.firstChild.firstChild for item in desctop.children if item.firstChild and hasattr(item.firstChild, "UIAAutomationId") and item.firstChild.UIAAutomationId == "ToastCenterScrollViewer"), False)
		if not notification:
			return
		button = next((item for item in notification.children if UIAid(item, "VerbButton")), None)
		if button: button.doAction()

	@script(description=_("Нажать на кнопку \"Отклонить вызов\" во время входящего звонка, кнопку \"Завершить вызов\" в процессе разговора, или покинуть голосовой чат если он активен."),
			gesture="kb:ALT+N")
	def script_callCancellation(self, gesture):
		# Сначала пытаемся найти кнопку в окне уведомления или в самом окне Unigram.
		# Если нашли — нажимаем её сами и НЕ отправляем жест дальше, иначе действие выполнится дважды.
		targetButton = None
		try:
			desctop = api.getDesktopObject()
			for window in desctop.children:
				if window.firstChild and UIAid(window.firstChild, "ToastCenterScrollViewer"):
					targetButton = next((item.next for item in window.firstChild.firstChild.children if UIAid(item, 'VerbButton')), None)
					if targetButton:
						break
				if window.name and (window.name == 'Unigram' or window.name.endswith('- Unigram')):
					targetButton = searchByCondition(window, lambda o: o.role == Role.BUTTON and (o.name == _tr('завершить') or UIAid(o, 'Dismiss')))
					if targetButton:
						break
		except Exception:
			log.debugWarning("UnigramPlus: ошибка поиска кнопки завершения вызова", exc_info=True)
			targetButton = None
		if targetButton:
			targetButton.doAction()
			return
		# кнопку не нашли — отдаём жест приложению
		gesture.send()


class UnigramPlusSettings(SettingsPanel):
	title = "UnigramPlusTiflocompMod"

	# listRecordingBehavior = {
		# "noSound": 'Без сигналов',
		# "withSoundAndPause": 'С сигналами и паузой',
		# "withSoundWithoutPause": 'С сигналами и без паузы'
	# }

	listVoiceTypeAfterChatName = {
		# "beforeName": _("Before chat name"),
		"beforeName": _("Перед названием чата"),
		# "afterName": _("After chat name"),
		"afterName": _("После названия чата"),
		# "don'tVoice": _("Do not speak chat type")
		"don'tVoice": _("Не произносить тип чата")
	}
	listAnnounceConnecting  = {
		"sound": _('сигнал'),
		"speech": _('речь'),
		"mute": _('не озвучивать')
	}
	listSaySenderName = {
		"none": _("Не проговаривать"),
		"sent": _("Только в отправленных сообщениях"),
		"received": _("Только в полученных сообщениях"),
		"all": _("Во всех сообщениях")
	}
	listFocusOnChatEntering = {
		"firstUnreadMessage": 'на первое непрочитанное сообщение',
		"unreadButton": 'на кнопку "Непрочитанные"',
		"unigramDefault": 'родное поведение Unigram'
	}


	list_actions_when_pressing_up_arrow_in_text_field = {
		# "block": _("Do nothing"),
		"block": _("Ничего не делать"),
		# "normal": _("Activate editing of last sent message"),
		"normal": _("Активировать редактирование последнего отправленного сообщения"),
		# "to_messages": _("Move focus to the last message in a chat"),
		"to_messages": _("Переместить фокус к последнему сообщению в чате"),
	}
	
	def makeSettings(self, settingsSizer):
		settingsSizerHelper = gui.guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		# Chat type announce mode
		# self.voiceTypeAfterChatName = settingsSizerHelper.addLabeledControl(_("Speak the type of chat in the chat list:")+".", wx.Choice, choices=[self.listVoiceTypeAfterChatName[item] for item in self.listVoiceTypeAfterChatName])
		self.voiceTypeAfterChatName = settingsSizerHelper.addLabeledControl(_("Произносить тип чата в списке чатов:")+".", wx.Choice, choices=[self.listVoiceTypeAfterChatName[item] for item in self.listVoiceTypeAfterChatName])
		self.voiceTypeAfterChatName.SetStringSelection(self.listVoiceTypeAfterChatName[conf.get("voiceTypeAfterChatName")])
		# Message sender announcement
		self.saySenderName = settingsSizerHelper.addLabeledControl(_("Произносить имя отправителя."), wx.Choice, choices=[self.listSaySenderName[item] for item in self.listSaySenderName])
		self.saySenderName.SetStringSelection(self.listSaySenderName[conf.get("saySenderName")])
		# Selecting the action when pressing the up arrow in the text editor
		self.action_when_pressing_up_arrow_in_text_field = settingsSizerHelper.addLabeledControl(
			# _("Action when pressing the up arrow in the message edit field")+".", wx.Choice, choices=list(self.list_actions_when_pressing_up_arrow_in_text_field.values()))
			_("Действие при нажатии стрелки вверх в поле ввода сообщения")+".", wx.Choice, choices=list(self.list_actions_when_pressing_up_arrow_in_text_field.values()))
		self.action_when_pressing_up_arrow_in_text_field.SetStringSelection(self.list_actions_when_pressing_up_arrow_in_text_field[conf.get("action_when_pressing_up_arrow_in_text_field")])
		# Announce the phrases "Administrator" and "Owner" on messages in communities
		self.notify_administrators_in_messages = settingsSizerHelper.addItem(wx.CheckBox(self, label=_('Произносить \"Админ\" и \"Владелец\" в именах отправителей.')))
		self.notify_administrators_in_messages.SetValue(conf.get("notify administrators in messages"))
		# добавляю свои галки
		# выбор поведения при записи голосового
		# self.recordingBehavior = settingsSizerHelper.addLabeledControl('Сигналы при записи голосового: ', wx.Choice, choices=[self.listRecordingBehavior[item] for item in self.listRecordingBehavior])
		# self.recordingBehavior.SetStringSelection(self.listRecordingBehavior[conf.get("recordingBehavior")])
		# сигнализировать на сообщениях со ссылкой
		self.beepOnMessagesWithLink = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Сигнализировать на сообщениях со ссылкой.")))
		self.beepOnMessagesWithLink.SetValue(conf.get("beepOnMessagesWithLink"))
		# сигнализировать на сообщениях с реакциями
		self.beepOnReactions= settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Сигнализировать на сообщениях с реакциями.")))
		self.beepOnReactions.SetValue(conf.get("beepOnReactions"))
		# звук при игнорировании сообщения
		self.playIgnoreSound= settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Звук при игнорировании сообщения.")))
		self.playIgnoreSound.SetValue(conf.get("playIgnoreSound"))
		# звук в результатах поиска
		self.playSearchResultSound= settingsSizerHelper.addItem(wx.CheckBox(self, label="Звук в результатах поиска"))
		self.playSearchResultSound.SetValue(conf.get("playSearchResultSound"))
		# индикация поля редактирования сообщения звуком
		self.messageFieldSound= settingsSizerHelper.addItem(wx.CheckBox(self, label='В поле ввода сообщения вместо слова "Редактор" играть звук.'))
		self.messageFieldSound.SetValue(conf.get("messageFieldSound"))
		# скрывать истории
		self.hideStories = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("скрыть Истории ")))
		self.hideStories.SetValue(conf.get("hideStories"))
		# скрывать элементы интерфейса, доступные по жестам
		self.hideElementsAccessibleByGestures= settingsSizerHelper.addItem(wx.CheckBox(self, label='Скрыть элементы интерфейса, доступные по жестам'))
		self.hideElementsAccessibleByGestures.SetValue(conf.get("hideElementsAccessibleByGestures"))
		# скрывать кнопку Настройки
		self.hideSettingsButton= settingsSizerHelper.addItem(wx.CheckBox(self, label='Скрыть кнопку Настройки (будут открываться только по жесту).'))
		self.hideSettingsButton.SetValue(conf.get("hideSettingsButton"))
		# Оставаться в папке чатов при нажатии Escape
		self.stayInFolderOnEscape = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Оставаться в папке чатов при нажатии Escape.")))
		self.stayInFolderOnEscape.SetValue(conf.get("stayInFolderOnEscape"))
		# ставить воспроизведение в плеере на паузу при выходе из чата
		self.pausePlaybackOnEscape = settingsSizerHelper.addItem(wx.CheckBox(self, label='Ставить голосовое или музыку на паузу при выходе из чата по Escape.'))
		self.pausePlaybackOnEscape.SetValue(conf.get("pausePlaybackOnEscape"))
		# произносить Premium-аккаунт в списке чатов
		self.sayPremiumInChatList = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить \"Premium-аккаунт\" в списке чатов.")))
		self.sayPremiumInChatList.SetValue(conf.get("sayPremiumInChatList"))
		# произносить  Верифицированный аккаунт в списке чатов
		self.sayVerified = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить \"Верифицированный аккаунт\" в списке чатов.")))
		self.sayVerified.SetValue(conf.get("sayVerified"))
		# произносить  Новая реакция в списке чатов
		self.sayNewReaction = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить \"Новая реакция\" в списке чатов.")))
		self.sayNewReaction.SetValue(conf.get("sayNewReaction"))
		# произносить "Без уведомлений" в списке чатов
		self.sayMutedInChatList = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить \"Без уведомлений\" в списке чатов.")))
		self.sayMutedInChatList.SetValue(conf.get("sayMutedInChatList"))
		# Произносить число новых сообщений перед именем чата
		self.newMessagesBeforeChatName = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить число новых сообщений перед названием чата.")))
		self.newMessagesBeforeChatName.SetValue(conf.get("newMessagesBeforeChatName"))
		# Произносить число упоминаний перед именем чата
		self.mentionsBeforeChatName = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить число упоминаний перед названием чата.")))
		self.mentionsBeforeChatName.SetValue(conf.get("mentionsBeforeChatName"))
		# поведение фокуса при входе в чат
		self.focusOnChatEntering= settingsSizerHelper.addLabeledControl('При входе в чат фокус ставить: ', wx.Choice, choices=[self.listFocusOnChatEntering[item] for item in self.listFocusOnChatEntering])
		self.focusOnChatEntering.SetStringSelection(self.listFocusOnChatEntering[conf.get("focusOnChatEntering")])
		# произносить хвост сообщения только по жесту
		self.sayMessageTail = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить время сообщения, количество просмотров и реакций только по жесту.")))
		self.sayMessageTail.SetValue(conf.get("sayMessageTail"))
		# произносить "изменено" в измененных сообщениях
		self.sayMessageWasChanged = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить \"изменено\" в измененных сообщениях.")))
		self.sayMessageWasChanged.SetValue(conf.get("sayMessageWasChanged"))
		# Переставлять "Голосовое" в начало сообщения перед именем отправителя
		self.voiceMessageFirst = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Произносить \"Голосовое\" перед именем отправителя.")))
		self.voiceMessageFirst.SetValue(conf.get("voiceMessageFirst"))
		# звук при достижении конца чата
		self.lastMessageSound = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Звук при достижении конца чата: ")))
		self.lastMessageSound.SetValue(conf.get("lastMessageSound"))
		# звук при пересылке
		self.soundOnForwarding= settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Звук при пересылке: ")))
		self.soundOnForwarding.SetValue(conf.get("soundOnForwarding"))
		# Processing messages containing links
		# self.actionDescriptionForLinks = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Read description of URLs attached to messages")+"."))
		self.actionDescriptionForLinks = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Читать описания ссылок прикреплённых к сообщениям")+"."))
		self.actionDescriptionForLinks.SetValue(conf.get("actionDescriptionForLinks"))
		# флажок не озвучивать запись голосовых
		self.noSoundsAtRecording = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Не озвучивать запись голосовых. ")))
		self.noSoundsAtRecording.SetValue(conf.get("noSoundsAtRecording"))
		# звук между сообщениями при непрерывном чтении
		self.soundAtContinuousReading = settingsSizerHelper.addItem(wx.CheckBox(self, label=_("Звук при непрерывном чтении.")))
		self.soundAtContinuousReading.SetValue(conf.get("soundAtContinuousReading"))
		# обработка объявления "Соединение"
		self.announceConnecting = settingsSizerHelper.addLabeledControl(_("Способ объявления процесса соединения. "), wx.Choice, choices=[self.listAnnounceConnecting[item] for item in self.listAnnounceConnecting])
		self.announceConnecting.SetStringSelection(self.listAnnounceConnecting[conf.get("announceConnecting")])

		# костыль для RHVoice, чтобы озвучивались кнопки-разделители в списке сообщений после заглушки мусорного слова "список"
		self.kostylRHVoice= settingsSizerHelper.addItem(wx.CheckBox(self, label='Костыль для синтезатора RHVoice, с которым иногда не озвучиваются кнопки-разделители в списке сообщений (требуется перезагрузка NVDA)'))
		self.kostylRHVoice.SetValue(conf.get("kostylRHVoice"))

	def get_key(self, d, value):
		for k, v in d.items():
			if v == value: return k

	def onSave(self):
		# добавляю свои настройки
		conf.set("beepOnMessagesWithLink", self.beepOnMessagesWithLink.IsChecked())
		conf.set("soundAtContinuousReading", self.soundAtContinuousReading.IsChecked())
		conf.set("beepOnReactions", self.beepOnReactions.IsChecked())
		conf.set("playIgnoreSound", self.playIgnoreSound.IsChecked())
		conf.set("playSearchResultSound", self.playSearchResultSound.IsChecked())
		conf.set("messageFieldSound", self.messageFieldSound.IsChecked())
		conf.set("sayMutedInChatList", self.sayMutedInChatList.IsChecked())
		conf.set("sayPremiumInChatList", self.sayPremiumInChatList.IsChecked())
		conf.set("stayInFolderOnEscape", self.stayInFolderOnEscape.IsChecked())
		conf.set("pausePlaybackOnEscape", self.pausePlaybackOnEscape.IsChecked())
		conf.set("sayMessageTail", self.sayMessageTail.IsChecked())
		conf.set("focusOnChatEntering", self.get_key(self.listFocusOnChatEntering, self.focusOnChatEntering.GetStringSelection()))
		conf.set("sayMessageWasChanged", self.sayMessageWasChanged.IsChecked())
		conf.set("hideStories", self.hideStories.IsChecked())
		conf.set("hideElementsAccessibleByGestures", self.hideElementsAccessibleByGestures.IsChecked())
		conf.set("hideSettingsButton", self.hideSettingsButton.IsChecked())
		conf.set("newMessagesBeforeChatName", self.newMessagesBeforeChatName.IsChecked())
		conf.set("mentionsBeforeChatName", self.mentionsBeforeChatName.IsChecked())
		conf.set("voiceMessageFirst", self.voiceMessageFirst.IsChecked())
		conf.set("lastMessageSound", self.lastMessageSound.IsChecked())
		conf.set("soundOnForwarding", self.soundOnForwarding.IsChecked())
		conf.set("sayVerified", self.sayVerified.IsChecked())
		conf.set("sayNewReaction", self.sayNewReaction.IsChecked())
		conf.set("noSoundsAtRecording", self.noSoundsAtRecording.IsChecked())
		# conf.set("recordingBehavior", self.get_key(self.listRecordingBehavior, self.recordingBehavior.GetStringSelection()))
		conf.set("voiceTypeAfterChatName", self.get_key(self.listVoiceTypeAfterChatName, self.voiceTypeAfterChatName.GetStringSelection()))
		conf.set("announceConnecting", self.get_key(self.listAnnounceConnecting, self.announceConnecting.GetStringSelection()))
		conf.set("saySenderName", self.get_key(self.listSaySenderName, self.saySenderName.GetStringSelection()))
		conf.set("notify administrators in messages",
		         self.notify_administrators_in_messages.IsChecked())
		conf.set("action_when_pressing_up_arrow_in_text_field", self.get_key(self.list_actions_when_pressing_up_arrow_in_text_field, self.action_when_pressing_up_arrow_in_text_field.GetStringSelection()))
		conf.set("actionDescriptionForLinks", self.actionDescriptionForLinks.IsChecked())
		conf.set("kostylRHVoice", self.kostylRHVoice.IsChecked())
		# conf.set("voiceFullDescriptionOfLinkToYoutube", self.voiceFullDescriptionOfLinkToYoutube.IsChecked())

