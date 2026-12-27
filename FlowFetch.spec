# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules,collect_data_files,collect_dynamic_libs,copy_metadata
import sys,sysconfig,os
from pathlib import Path
root=Path(SPECPATH)
packages=Path(sysconfig.get_path('purelib'))
datas=[];bins=[];hidden=['socks','yt_dlp_ejs.yt.solver','pillow_heif','_pillow_heif','rawpy','shiboken6','sherpa_onnx.lib._sherpa_onnx']
for name in ['gallery_dl','yt_dlp.extractor','yt_dlp_ejs','streamlink','pillow_heif','sherpa_onnx','rawpy']:
    hidden+=collect_submodules(name,filter=lambda n:not ('.tests.' in n or n.endswith('.tests')))
for name in ('yt_dlp_ejs','pycountry','gallery_dl','streamlink','certifi','opencc'):
    datas+=collect_data_files(name)
# Streamlink discovers plugins as ordinary files via its module finder.
datas+=collect_data_files('streamlink.plugins',include_py_files=True)
for name in ['yt-dlp','yt-dlp-ejs','gallery-dl','streamlink','PySide6-Essentials','pillow','pillow-heif','rawpy','sherpa-onnx','sherpa-onnx-core','numpy','pycountry','websockets','requests','urllib3','certifi','idna','pycryptodome','pycryptodomex']:
    datas+=copy_metadata(name)
datas+=copy_metadata('opencc-python-reimplemented')
for name in ('sherpa_onnx','rawpy','pillow_heif'):
    bins+=collect_dynamic_libs(name)
bins+=[(str(p),'.') for p in packages.glob('libheif-*.dll')]
excludes=['pytest','unittest.mock.tests','tkinter','IPython','matplotlib','torch','scipy','pandas','PySide6.QtWebEngineWidgets','PySide6.QtWebEngineCore','PySide6.QtQml','PySide6.QtQuick','PySide6.QtDesigner','PySide6.QtPdf','PySide6.QtMultimedia','PySide6.QtOpenGL','PySide6.QtPrintSupport','PySide6.QtSql','PySide6.QtHelp','PySide6.QtTest']
app=Analysis([str(root/'main.py')],pathex=[str(root)],binaries=bins,datas=datas,hiddenimports=sorted(set(hidden)),
    hookspath=[],hooksconfig={},runtime_hooks=[],excludes=excludes,noarchive=False,optimize=0)
host=Analysis([str(root/'native_host.py')],pathex=[str(root)],binaries=[],datas=[],hiddenimports=[],
    hookspath=[],hooksconfig={},runtime_hooks=[],excludes=excludes+['PySide6','streamlink','numpy','yt_dlp','sherpa_onnx'],noarchive=False,optimize=0)
opts=dict(exclude_binaries=True,debug=False,strip=False,upx=False,icon=str(root/'assets/flow.ico'))
mainexe=EXE(PYZ(app.pure),app.scripts,[],name='FlowFetch',console=False,version=str(root/'installer/windows.ver'),**opts)
hostexe=EXE(PYZ(host.pure),host.scripts,[],name='FlowFetchHost',console=True,hide_console='hide-early',**opts)
dist=COLLECT(mainexe,hostexe,app.binaries,host.binaries,app.datas,host.datas,strip=False,upx=False,name='FlowFetch')
