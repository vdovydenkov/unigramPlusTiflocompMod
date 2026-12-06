import wx
import gui


class TextWindow(wx.Frame):

	def __init__(self, text, title, readOnly=True, insertionPoint=0):
		# wx.FRAME_FLOAT_ON_PARENT держит окно поверх родителя и не даёт ему потеряться за главным окном NVDA
		super(TextWindow, self).__init__(gui.mainFrame, title=title, style=wx.DEFAULT_FRAME_STYLE | wx.FRAME_FLOAT_ON_PARENT)
		sizer = wx.BoxSizer(wx.VERTICAL)
		style = wx.TE_MULTILINE | wx.TE_RICH
		if readOnly:
			style |= wx.TE_READONLY
		self.outputCtrl = wx.TextCtrl(self, style=style)
		self.outputCtrl.Bind(wx.EVT_KEY_DOWN, self.onOutputKeyDown)
		sizer.Add(self.outputCtrl, proportion=1, flag=wx.EXPAND)
		self.SetSizer(sizer)
		sizer.Fit(self)
		self.outputCtrl.SetValue(text)
		self.outputCtrl.SetFocus()
		self.outputCtrl.SetInsertionPoint(insertionPoint)
		self.Raise()
		self.Maximize()
		self.Show()

	def onOutputKeyDown(self, event):
		if event.GetKeyCode() == wx.WXK_ESCAPE:
			# окно закрывается — дальше событие передавать некуда, иначе получим
			# обращение к уже уничтоженному виджету
			self.Close()
			return
		event.Skip()

# добавляю класс для модального окна. 
class ModalDialog(wx.Dialog):
	def __init__(self, parent=None, msg=""):
		super().__init__(parent, title="Внимание!")
		
		# Создаем панель для размещения элементов
		panel = wx.Panel(self)
		
		# Добавляем текстовый элемент
		text = wx.StaticText(panel, label=msg, style=wx.ALIGN_CENTER)
		
		# Кнопка OK
		ok_button = wx.Button(panel, label="OK")
		ok_button.Bind(wx.EVT_BUTTON, self.on_close)
		
		# Компоновка элементов
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(text, proportion=0, flag=wx.ALL | wx.CENTER, border=15)
		sizer.Add(ok_button, proportion=0, flag=wx.ALL | wx.CENTER, border=10)
		
		panel.SetSizer(sizer)
		
		# Устанавливаем размер окна
		self.Fit()
	
	def on_close(self, event):
		self.Close()  # Закрываем окно при нажатии кнопки ОК

'''
# Создание приложения
app = wx.App()
# Передача текста через параметр
msg = "В лесу родилась елочка!"
dialog = ModalDialog(msg=msg)
dialog.ShowModal()  # Показываем модальное окно
dialog.Destroy()  # Уничтожаем объект диалога после закрытия
закрывающие '''