# -*- coding:utf-8 -*-
import json
import os
import wx
import addonHandler
import globalVars
import gui
from logHandler import log

addonHandler.initTranslation()


class ChatAliasesStore:
	"""Хранилище пользовательских псевдонимов для названий чатов/каналов/групп."""

	def __init__(self):
		self.path = os.path.join(
			globalVars.appArgs.configPath,
			"UnigramPlusTiflocompMod_chatAliases.json",
		)
		self._aliases = {}
		self._load()

	def _load(self):
		if not os.path.exists(self.path):
			self._aliases = {}
			return
		try:
			with open(self.path, "r", encoding="utf-8") as f:
				data = json.load(f)
			if isinstance(data, dict):
				self._aliases = {
					str(k): str(v)
					for k, v in data.items()
					if isinstance(k, str) and isinstance(v, str) and v.strip()
				}
			else:
				log.warning("UnigramPlus: некорректный формат файла псевдонимов чатов, сбрасываем в пустой словарь")
				self._aliases = {}
		except Exception:
			log.warning("UnigramPlus: не удалось прочитать файл псевдонимов чатов", exc_info=True)
			self._aliases = {}

	def _save(self):
		tmpPath = self.path + ".tmp"
		try:
			with open(tmpPath, "w", encoding="utf-8") as f:
				json.dump(self._aliases, f, ensure_ascii=False, indent=2)
			os.replace(tmpPath, self.path)
		except Exception:
			log.error("UnigramPlus: не удалось сохранить файл псевдонимов чатов", exc_info=True)
			try:
				if os.path.exists(tmpPath):
					os.remove(tmpPath)
			except OSError:
				pass

	def get(self, originalName):
		if not originalName:
			return originalName
		return self._aliases.get(originalName, originalName)

	def getAlias(self, originalName):
		if not originalName:
			return None
		return self._aliases.get(originalName)

	def set(self, originalName, newName):
		cleaned = (newName or "").strip()
		if not cleaned or cleaned == originalName:
			if originalName in self._aliases:
				del self._aliases[originalName]
				self._save()
			return originalName
		self._aliases[originalName] = cleaned
		self._save()
		return cleaned


chatAliases = ChatAliasesStore()
_dialogOpen = False


class RenameChatDialog(wx.Dialog):
	"""Модальный диалог переименования отображения чата по F2."""

	def __init__(self, parent, originalName, currentName):
		super().__init__(parent, title=_("Переименование чата"))
		self._originalName = originalName

		mainSizer = wx.BoxSizer(wx.VERTICAL)

		label = wx.StaticText(
			self,
			label=_("Новое название (стрелка вниз — исходное):"),
		)
		mainSizer.Add(label, flag=wx.ALL, border=10)

		choices = [currentName] if currentName == originalName else [currentName, originalName]
		self.combo = wx.ComboBox(
			self,
			value=currentName,
			choices=choices,
			style=wx.CB_DROPDOWN | wx.TE_PROCESS_ENTER,
			size=(420, -1),
		)
		self.combo.SetSelection(0)
		self.combo.Bind(wx.EVT_TEXT_ENTER, self._onOk)
		mainSizer.Add(self.combo, flag=wx.EXPAND | wx.LEFT | wx.RIGHT, border=10)

		btnSizer = wx.StdDialogButtonSizer()
		okBtn = wx.Button(self, wx.ID_OK, _("ОК"))
		okBtn.SetDefault()
		cancelBtn = wx.Button(self, wx.ID_CANCEL, _("Отмена"))
		btnSizer.AddButton(okBtn)
		btnSizer.AddButton(cancelBtn)
		btnSizer.Realize()
		mainSizer.Add(btnSizer, flag=wx.ALL | wx.ALIGN_RIGHT, border=10)

		self.SetEscapeId(wx.ID_CANCEL)
		self.SetSizerAndFit(mainSizer)
		self.CentreOnScreen()

		self.combo.SetFocus()
		self.combo.SelectAll()

	def _onOk(self, event):
		self.EndModal(wx.ID_OK)

	def getValue(self):
		return self.combo.GetValue()


def openRenameChatDialog(originalName, onSaved=None):
	"""Открывает диалог переименования чата в UI-потоке wx."""
	global _dialogOpen
	if _dialogOpen or not originalName:
		return
	_dialogOpen = True

	def _show():
		global _dialogOpen
		currentName = chatAliases.get(originalName)
		gui.mainFrame.prePopup()
		try:
			dlg = RenameChatDialog(gui.mainFrame, originalName, currentName)
			try:
				if dlg.ShowModal() == wx.ID_OK:
					newDisplay = chatAliases.set(originalName, dlg.getValue())
					if onSaved:
						onSaved(newDisplay)
			finally:
				dlg.Destroy()
		finally:
			gui.mainFrame.postPopup()
			_dialogOpen = False

	wx.CallAfter(_show)
