"""Optional single-user loopback interface for the offline figure library."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import threading
from urllib.parse import unquote
import webbrowser

from build_atlas import render_atlas
from local_collection import ATLAS, atomic, editing, save, stock_rows
from paper_library import import_many, revise

MAX_BYTES=128*1024*1024


class Session(ThreadingHTTPServer):
    def __init__(self,root,library):
        self.root=root
        self.guard=threading.Lock()
        self.prefix='/'+secrets.token_urlsafe(24)+'/'
        with editing(root) as db:
            self.stock=stock_rows(root,db,library)
            self.refresh(db)
        super().__init__(('127.0.0.1',0),Handler)
        self.host=f'127.0.0.1:{self.server_port}'
        self.url='http://'+self.host+self.prefix

    def refresh(self,db):
        import copy
        rows=save(self.root,db,self.stock)
        preview=copy.deepcopy(rows)
        images={}
        for row in preview:
            row['links'].pop('本地 PDF',None)
            # Only the catalog's verified PNGs are served, never PDFs or file paths.
            if row.get('src'):
                asset='img/'+row['id']+'.png'
                base=self.root if row.get('user') else Path(db['library'])
                images[asset]=(base/row['path'],row['sha256'])
                row['src']=asset
        self.page=render_atlas(preview,live=True)
        self.images=images


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,code,content,kind='application/json'):
        if not isinstance(content,bytes):
            content=json.dumps(content,ensure_ascii=False).encode('utf8')
        self.send_response(code)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(content)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(content)

    def route(self):
        if self.headers.get('Host')==self.server.host and self.path.startswith(self.server.prefix):
            return self.path[len(self.server.prefix):]
        return None

    def do_GET(self):
        import hashlib
        key=self.route()
        if key=='':
            return self.reply(200,self.server.page,'text/html; charset=utf-8')
        if key in self.server.images:
            path,sha=self.server.images[key]
            try:
                data=path.read_bytes()
                if hashlib.sha256(data).hexdigest()==sha:
                    return self.reply(200,data,'image/png')
            except OSError:
                pass
        self.reply(404,{'message':'找不到资源'})

    def do_POST(self):
        route=self.route()
        if (route not in ('import','edit') or self.headers.get('Origin')!='http://'+self.server.host
                or self.headers.get('X-Atlas')!='local'):
            return self.reply(403,{'message':'请从当前本机图谱入口操作。'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size<=0 or size>(MAX_BYTES if route=='import' else 32768):
                return self.reply(413,{'message':'文件过大或为空。超过 128 MiB 请使用命令行导入。'})
            self.connection.settimeout(60)
            with self.server.guard, editing(self.server.root) as db:
                if route=='import':
                    name=Path(unquote(self.headers.get('X-Name','')).replace('\\','/')).name
                    if not name.lower().endswith('.pdf') or len(name)>256:
                        raise ValueError('请选择 PDF')
                    with TemporaryDirectory(prefix='sf-atlas-') as folder:
                        path=Path(folder)/'upload.pdf'
                        remaining=size
                        with path.open('wb') as fp:
                            while remaining:
                                buf=self.rfile.read(min(remaining,1024*1024))
                                if not buf:
                                    raise ValueError('文件读取中断')
                                fp.write(buf)
                                remaining-=len(buf)
                        result=import_many(self.server.root,db,[path],display=name)
                    atomic(self.server.root/'last-import.json',result)
                    info=result[0]
                else:
                    change=json.loads(self.rfile.read(size))
                    category=int(change['category'])
                    if not 0<=category<=7:
                        raise ValueError('请选择分类')
                    revise(db,change['id'],name=str(change['name']),layout=str(change['layout']),
                           category=category,tags=str(change['tags']),note=str(change['note']),
                           confirm=change.get('confirm') is True,hidden=change.get('hide') is True)
                    info={'status':'updated'}
                self.server.refresh(db)
            return self.reply(200,info)
        except (OSError,KeyError,TypeError,ValueError,AttributeError) as exc:
            return self.reply(400,{'message':str(exc)[:300]})


def serve(root,library,launch):
    with Session(root,library) as server:
        print('本机导入页',server.url,flush=True)
        print('离线图谱',root/ATLAS,'\n使用 Ctrl+C 停止服务。',flush=True)
        if launch:
            webbrowser.open(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
