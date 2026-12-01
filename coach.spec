# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_all

block_cipher = None
here = os.path.abspath(SPECPATH)

ort_datas, ort_binaries, ort_hiddenimports = collect_all('onnxruntime')

a = Analysis(
    ['app.py'],
    pathex=[here],
    binaries=ort_binaries,
    datas=[
        ('theme.qss', '.'),
        ('models', 'models'),
        ('fixtures', 'fixtures'),
        ('builds', 'builds'),
        ('champion_threats.json', '.'),
    ] + ort_datas,
    hiddenimports=[
        'widgets',
        'widgets.main_window',
        'widgets.titlebar',
        'widgets.offline_panel',
        'widgets.champselect_panel',
        'widgets.ingame_panel',
        'widgets.settings_panel',
        'widgets.common',
        'viewmodel',
        'buildlogic',
        'champselect',
        'champselect_screen',
        'constants',
        'ddragon',
        'hudfuse',
        'jamo',
        'lcuwrite',
        'liveclient',
        'paddleocr_rec',
        'screenfeed',
        'wrapko',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'matplotlib', 'scipy', 'PIL'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='lol-coach',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='lol-coach',
)
