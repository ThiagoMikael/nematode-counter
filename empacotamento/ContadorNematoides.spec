# PyInstaller: executável da interface do laboratório (Windows e macOS).
# Gerar com: pyinstaller --noconfirm --clean empacotamento/ContadorNematoides.spec
import sys
from pathlib import Path

RAIZ = Path(SPECPATH).parent
SISTEMA = RAIZ / "sistema"

# Módulos do Qt que a interface não usa: tirar deixa o executável bem menor.
QT_SEM_USO = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel", "PySide6.QtWebSockets", "PySide6.Qt3DCore", "PySide6.Qt3DRender",
    "PySide6.Qt3DExtras", "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DAnimation",
    "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickWidgets", "PySide6.QtQml",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors",
    "PySide6.QtSerialPort", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner",
    "PySide6.QtHelp", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtRemoteObjects",
    "PySide6.QtScxml", "PySide6.QtSpatialAudio", "PySide6.QtTextToSpeech", "PySide6.QtHttpServer",
    "tkinter", "torch", "ultralytics", "cv2", "numpy", "matplotlib",
]

a = Analysis(
    [str(SISTEMA / "interface_laboratorio.py")],
    pathex=[str(SISTEMA)],
    hiddenimports=["cliente_laboratorio", "envio_lote", "laudo", "gerenciador_armazenamento"],
    excludes=QT_SEM_USO,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ContadorNematoides",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="ContadorNematoides", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(coll, name="ContadorNematoides.app", bundle_identifier="br.ufsm.contadornematoides")
