"""Windows GUI entry point; offline speech workers are isolated from the GUI singleton."""
from __future__ import annotations
import os,sys,traceback,time
from pathlib import Path

def application():
    if '--self-test' in sys.argv and 'FLOWFETCH_HOME' not in os.environ:
        import tempfile
        os.environ['FLOWFETCH_HOME']=tempfile.mkdtemp(prefix='flowfetch-check-')
    from flowfetch.core import DATA,Settings,ROOT,VERSION,available_dir,scrub
    if len(sys.argv)==3 and sys.argv[1]=='--transcribe-worker':
        from flowfetch.speech import worker
        return worker(sys.argv[2])
    if os.name=='nt':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('FlowFetch.Desktop')
    from PySide6.QtWidgets import QApplication,QMessageBox
    from PySide6.QtCore import QTimer,QLockFile,Qt
    from PySide6.QtNetwork import QLocalServer,QLocalSocket
    from flowfetch.widgets import apply_theme, tr
    from flowfetch.window import MainWindow
    from hashlib import sha256
    app=QApplication([sys.argv[0]]);app.setApplicationName('FlowFetch');app.setApplicationVersion(VERSION)
    app.setOrganizationName('FlowFetch');app.setQuitOnLastWindowClosed(True)
    available_dir(DATA)
    testing='--self-test' in sys.argv
    cfg=Settings(language='zh',output=str(DATA/'验证导出'),proxy='direct') if testing else Settings.load()
    app_key='FlowFetch-'+sha256(str(DATA.resolve()).casefold().encode('utf-8')).hexdigest()[:20]
    lock=QLockFile(str(DATA/'desktop.lock'))
    if not lock.tryLock(50):
        for _ in range(15):
            sock=QLocalSocket();sock.connectToServer(app_key)
            if sock.waitForConnected(250):
                sock.write(b'show');sock.flush();sock.waitForBytesWritten(300);sock.disconnectFromServer();return 0
            time.sleep(.15)
        if not lock.tryLock(150):return 1
    apply_theme(app,cfg)
    server=QLocalServer(app);server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(app_key)
    window=MainWindow(cfg)
    def signal():
        while server.hasPendingConnections():
            pending=server.nextPendingConnection()
            if pending:pending.disconnectFromServer();pending.deleteLater()
        window.wake()
    server.newConnection.connect(signal)
    if testing:
        from flowfetch.selftest import run
        window.test_mode=True
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show();QTimer.singleShot(50,lambda:run(app,window))
    else:window.show()
    try:return app.exec()
    finally:
        window.jobs.shutdown();server.close();lock.unlock()

def log_error(kind,error,tb):
    from flowfetch.core import DATA,scrub
    try:
        DATA.mkdir(parents=True,exist_ok=True)
        message=''.join(traceback.format_exception(kind,error,tb))
        lines=scrub(message)
        p=DATA/'desktop.log'
        with p.open('w' if p.is_file() and p.stat().st_size>250000 else 'a',encoding='utf8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S')+'\n'+lines+'\n')
    except Exception:pass
    if sys.stderr:sys.__excepthook__(kind,error,tb)
    if '--self-test' not in sys.argv and '--transcribe-worker' not in sys.argv:
        try:
            from PySide6.QtWidgets import QApplication,QMessageBox
            if QApplication.instance():
                QMessageBox.warning(None,'拾流  FlowFetch','当前操作未完成，请检查输入或重试。\n'+str(error)[:280])
        except Exception:pass

if __name__=='__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    sys.excepthook=log_error
    raise SystemExit(application())
