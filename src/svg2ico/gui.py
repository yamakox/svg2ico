import wx
import wx.lib.scrolledpanel as scrolled
from .converter import convert
from PIL import Image
from pathlib import Path
import threading
import logging
from importlib.metadata import version, metadata
from .converter import PRESET_ICO_SIZES
import sys

# MARK: define constants
WINDOW_SIZE = (510, 320)
BITMAP_SIZE = 48
PRESETS = list(PRESET_ICO_SIZES.keys())
PACKAGE_NAME = metadata(__package__).get('Name')

# MARK: thread event
myEVT_FILE_CONVERTED = wx.NewEventType()
EVT_FILE_CONVERTED = wx.PyEventBinder(myEVT_FILE_CONVERTED, expectedIDs=1)


class FileConvertedEvent(wx.ThreadEvent):
    def __init__(self, file_name):
        super().__init__(myEVT_FILE_CONVERTED)
        self.SetString(file_name)


# MARK: app instance
class MainApp(wx.App):
    def __init__(self, preset: str, *args, **kw):
        self.preset = preset
        super().__init__(*args, **kw)

    def OnInit(self):
        self.frame = MainFrame(self.preset, None)
        self.frame.Show()
        return True


# MARK: FileDropTarget implementation
class FileDropTarget(wx.FileDropTarget):
    def __init__(self, window: 'MainFrame'):
        super().__init__()
        self.window = window

    def OnDropFiles(self, x, y, filenames):
        self.window.convert_files(filenames)
        return True


# MARK: main window
class MainFrame(wx.Frame):
    def __init__(self, preset: str, parent: wx.Window | None = None, *args, **kw):
        super().__init__(parent=parent, title=f'{PACKAGE_NAME} v{version(PACKAGE_NAME)}', *args, **kw)
        base_path = Path(__file__).parent.resolve()
        self.blank_bitmap = wx.Bitmap(BITMAP_SIZE, BITMAP_SIZE)

        self.SetSize(self.FromDIP(wx.Size(*WINDOW_SIZE)))
        self.SetIcon(wx.Icon(str(base_path / 'example.drawio.ico')))
        if sys.platform == 'darwin':
            # Applicationメニューを表示してQuit(Cmd+Q)できるようにする
            menu_bar = wx.MenuBar()
            self.SetMenuBar(menu_bar)

        self.Bind(EVT_FILE_CONVERTED, self.__on_file_converted)

        panel = wx.Panel(self)
        sizer = wx.FlexGridSizer(3, 1, gap=wx.Size(10, 10))
        sizer.AddGrowableRow(1)
        sizer.AddGrowableCol(0)

        preset_panel = wx.Panel(panel)
        preset_sizer = wx.GridSizer(1, len(PRESETS), gap=wx.Size(10, 10))
        style = wx.RB_GROUP
        self.preset_buttons: dict[str, wx.RadioButton] = {}
        for i in PRESETS:
            self.preset_buttons[i] = wx.RadioButton(preset_panel, label=i, style=style)
            preset_sizer.Add(self.preset_buttons[i], flag=wx.ALIGN_CENTER)
            style = 0
        self.preset_buttons[preset].SetValue(True)
        preset_panel.SetSizer(preset_sizer)
        sizer.Add(preset_panel, flag=wx.TOP | wx.ALIGN_CENTER | wx.BOTTOM, border=8)  # 0行目

        self.preview_panel = scrolled.ScrolledPanel(panel)
        self.preview_panel.SetAutoLayout(True)
        self.preview_sizer = wx.WrapSizer(wx.HORIZONTAL)
        self.preview_panel.SetSizer(self.preview_sizer)
        # self.preview = wx.StaticBitmap(panel, bitmap=self.blank_bitmap)
        sizer.Add(self.preview_panel, flag=wx.EXPAND | wx.TOP | wx.LEFT | wx.RIGHT | wx.BOTTOM)  # 1行目

        label = wx.StaticText(panel, label='Drag and drop SVG files here')
        sizer.Add(label, flag=wx.TOP | wx.ALIGN_CENTER | wx.BOTTOM, border=8)  # 2行目

        panel.SetSizerAndFit(sizer)

        panel.SetDropTarget(FileDropTarget(self))
        self.thread = None

        self.Bind(wx.EVT_CLOSE, self.__on_close)

    def add_thumbnail(self, bitmap: wx.Bitmap):
        sb = wx.StaticBitmap(self.preview_panel, bitmap=bitmap)
        self.preview_sizer.Add(sb, proportion=0, flag=wx.ALL, border=10)
        self.preview_panel.SetupScrolling(scroll_x=True, scroll_y=True, scrollIntoView=True, scrollToTop=False)

    def get_selected_preset(self) -> str:
        for i in self.preset_buttons.keys():
            if self.preset_buttons[i].GetValue():
                return i
        return None

    def convert_files(self, filenames):
        if self.thread:
            wx.MessageBox(
                f'Processing in progress. Please wait a moment.',
                parent=self,
                style=wx.OK_DEFAULT | wx.ICON_ERROR,
            )
            return

        preset = self.get_selected_preset()
        if not preset:
            wx.MessageBox(
                f'icon preset is not selected.',
                parent=self,
                style=wx.OK_DEFAULT | wx.ICON_ERROR,
            )
            return

        self.preview_sizer.Clear(True)
        self.thread = threading.Thread(
            target=self.__worker,
            args=(preset, filenames.copy()),
            daemon=True,
        )
        self.thread.start()

    def __worker(self, preset, filenames):
        for filename in filenames:
            if not self.thread:
                return
            self.__convert(preset, filename)
        self.thread = None

    def __stop_worker(self):
        th = self.thread
        if th:
            self.thread = None
            th.join()

    def __convert(self, preset, filename):
        try:
            output = convert(preset, filename)
            event = FileConvertedEvent(output)
            wx.QueueEvent(self, event.Clone())
        except Exception as excep:
            logging.error(f'Error occurred in __convert method: {str(excep)}')
            event = FileConvertedEvent('')
            wx.QueueEvent(self, event.Clone())

    def __on_file_converted(self, event):
        file_name = event.GetString()
        if file_name:
            image = (
                Image.open(file_name)  # 1枚目のみ読み込む
                .resize((BITMAP_SIZE, BITMAP_SIZE), Image.Resampling.LANCZOS)
                .convert('RGBA')
            )
            self.add_thumbnail(_convert_image_to_bitmap(image))
        else:
            self.add_thumbnail(self.blank_bitmap)

    def __on_close(self, event):
        if self.thread:
            wx.MessageBox(
                f'Processing in progress. Please wait a moment.',
                parent=self,
                style=wx.OK_DEFAULT | wx.ICON_ERROR,
            )
            event.Veto()
            return
        event.Skip()


# MARK: private functions
def _convert_image_to_bitmap(image: Image) -> wx.Bitmap:
    w, h = image.size
    rgba_data = image.tobytes()

    # RGBとAlphaを分離
    rgb_data = bytearray()
    alpha_data = bytearray()
    for i in range(0, len(rgba_data), 4):
        r, g, b, a = rgba_data[i : i + 4]
        rgb_data.extend((r, g, b))
        alpha_data.append(a)

    wx_image = wx.Image(w, h)
    wx_image.SetData(bytes(rgb_data))  # RGB部分を設定
    wx_image.SetAlpha(bytes(alpha_data))  # アルファチャンネル設定

    return wx_image.ConvertToBitmap()
