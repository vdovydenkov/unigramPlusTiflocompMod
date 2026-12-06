# -*- coding: UTF-8 -*-

import addonHandler
import gui
import wx
import os
import globalVars

addonHandler.initTranslation()

def onInstall():
	# удаляем только другие копии аддона, но не текущую установку (раньше удалялся и сам себя)
	ownPath = os.path.normcase(os.path.abspath(os.path.dirname(__file__)))
	for addon in addonHandler.getAvailableAddons():
		if addon.manifest['name'] != "UnigramPlusTiflocompMod":
			continue
		if os.path.normcase(os.path.abspath(addon.path)) == ownPath:
			continue
		addon.requestRemove()