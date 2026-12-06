from configobj import ConfigObj
from configobj.validate import Validator
import os
import globalVars
import languageHandler
import addonHandler
from logHandler import log
addonHandler.initTranslation()

# lang = languageHandler.getLanguage().split("_")[0]
lang='ru'

listLanguages = {
	# Arabic
	"ar": _("Арабский"),
	# Belarus
	"be": _("Беларусский"),
	# Czech
	"cs": _("Чешский"),
	# English
	"en": _("Английский"),
	# French
	"fr": _("Французский"),
	# Finnish
	"fi": _("Финский"),
	# Slovak
	"sl": _("Словацкий"),
	# Norwegian
	"nb": _("Норвежский"),
	# German
	"de": _("Немецкий"),
	# Italian
	"it": _("Итальянский"),
	# Persian
	"fa": _("Персидский"),
	# Polish
	"pl": _("Польский"),
	# Portuguese
	"pt": _("Португальский"),
	# Russian
	"ru": _("Русский"),
	# Spanish
	"es": _("Испанский"),
	# Turkish
	"tr": _("Турецкий"),
	# Ukrainian
	"uk": _("Украинский"),
	# Croatian
	"hr": _("Хорватский"),
	# Serbian
	"sr": _("Сербский"),
	# Chinese (Traditional)
	"zh": _("Китайский (традиционный)"),
}

spec = (
	"beepOnMessagesWithLink = boolean(default=True)",
	"beepOnReactions = boolean(default=False)",
	"sayMutedInChatList = boolean(default=False)",
	"sayPremiumInChatList = boolean(default=False)",
	"sayMessageTail = boolean(default=True)",
	"sayMessageWasChanged = boolean(default=True)",
	"hideStories = boolean(default=True)",
	"hideSettingsButton = boolean(default=False)",
	"newMessagesBeforeChatName = boolean(default=False)",
	"mentionsBeforeChatName = boolean(default=False)",
	"voiceMessageFirst = boolean(default=False)",
	"messageHeaderAtTheEnd = boolean(default=False)",
	"messagesWithoutSmiles = boolean(default=False)",
	"headersWithoutSmiles = boolean(default=False)",
	"sayNewReaction = boolean(default=True)",
	"sayVerified = boolean(default=True)",
	"defaultChatFolderIndex = integer(default=0)",
	"lang = string(default='ru')",
	"lastMessageSound = boolean(default=True)",
	"soundOnForwarding = boolean(default=True)",
	"noSoundsAtRecording = boolean(default=False)",
	"voiceTypeAfterChatName = string(default=don'tVoice)",
	"announceConnecting = string(default=sound)",
	"actionDescriptionForLinks = boolean(default=True)",
	"isAnnouncesAnswers = boolean(default=True)",
	"saySenderName = string(default=all)",
	"focusOnChatEntering = string(default=firstUnreadMessage)",
	"report premium accounts = boolean(default=True)",
	"automatically announce new messages = boolean(default=False)",
	"automatically announce activity in chats = boolean(default=False)",
	"notify administrators in messages = boolean(default=False)",
	"action_when_pressing_up_arrow_in_text_field = string(default=to_messages)",
	"soundAtContinuousReading= boolean(default=False)",
	"linkHz= float(default=130.8)",
	"linkMs= integer(default=20)",
	"reactionsHz= float(default=200)",
	"reactionsMs= integer(default=20)",
	"searchResultsHz= float(default=4000)",
	"searchResultsMs= integer(default=1)",
	"playMenuChoiceSound= integer(default=1)",
	"playIgnoreSound = boolean(default=True)",
	"playSearchResultSound = boolean(default=True)",
	"messageFieldSound = boolean(default=True)",
	"ignoreStatus= integer(default=2)",
	"stayInFolderOnEscape = boolean(default=True)",
	"pausePlaybackOnEscape= boolean(default=True)",
	"hideElementsAccessibleByGestures= boolean(default=False)",
	"kostylRHVoice = boolean(default=False)",
)

class cnf:
	def __init__(self):
		# Keep the legacy filename so existing UnigramPlusRussianMod users retain their settings.
		self.path = os.path.join(globalVars.appArgs.configPath, "UnigramPlusRussianMod.ini")
		self.conf = ConfigObj(self.path, configspec=spec)
		validator = Validator()
		self.conf.validate(validator, copy=True)
		self.conf.write()

	def get(self, key):
		return self.conf[key]

	def set(self, key, value):
		self.conf[key] = value
		self.conf.write()


def _createConf():
	"""Создаёт конфиг; если файл повреждён — удаляет его и создаёт заново."""
	try:
		return cnf()
	except Exception:
		log.warning("Файл настроек UnigramPlusRussianMod не читается, пересоздаём", exc_info=True)
		# This recovery path also intentionally uses the legacy settings filename.
		path = os.path.join(globalVars.appArgs.configPath, "UnigramPlusRussianMod.ini")
		try:
			os.remove(path)
		except FileNotFoundError:
			# файла и так нет — это нормально, просто создадим заново
			pass
		except OSError:
			log.error("Не удалось удалить повреждённый файл настроек", exc_info=True)
		return cnf()


conf = _createConf()
	