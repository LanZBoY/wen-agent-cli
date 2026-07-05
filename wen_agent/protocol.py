"""UI 與 worker 之間的佇列協定。

佇列裡流動的東西：使用者輸入的字串（一般訊息），或以下幾種控制訊號
（sentinel 物件，由 UI 依 slash 指令送出，worker 端 isinstance 分辨處理）。
兩邊都 import 這裡，避免彼此循環相依。
"""


class Clear:
    """/clear：清空對話歷史。"""


class ListModels:
    """/models：請 worker 抓並列出免費模型。"""


class SetModel:
    """/model <arg>：arg 可為清單編號或模型 id。"""

    def __init__(self, arg: str) -> None:
        self.arg = arg


CLEAR = Clear()  # 無狀態，共用單一實例即可

QueueItem = str | Clear | ListModels | SetModel
