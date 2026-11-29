#!/usr/bin/env python3
"""DoL Embedded Mod Manager v0.1.20 — 內嵌模組管理工具（實驗性）。"""
import sys, argparse, base64, datetime, hashlib, io, json, os, re, shutil, tempfile, zipfile
from pathlib import Path
import shlex

SCRIPT_NAME = Path(__file__).name
SCRIPT_COMMAND = "python " + shlex.quote(SCRIPT_NAME)

# 僅接受獨立 script 中的 JSON 陣列，不執行遊戲 JavaScript。
PAT = re.compile(rb'(<script\b[^>]*>\s*(?:window\.)?modDataValueZipList\s*=\s*)(\[[\s\S]*?\])(\s*;?\s*</script\s*>)', re.I)


# 僅在字串外處理註解與末尾逗號，保留行號及欄位。
def parse_json(text, source, verbose=False):
    text = text.lstrip('\ufeff')
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    pattern = re.compile(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/', re.MULTILINE)
    def strip_comment(m):
        v = m.group()
        return v if v.startswith('"') else ''.join(c if c in '\r\n' else ' ' for c in v)
    cleaned = pattern.sub(strip_comment, text)
    cleaned = re.sub(r'"(?:\\.|[^"\\])*"|,(?=\s*[\]}])',
                     lambda m: ' ' if m.group() == ',' else m.group(), cleaned)
    try:
        result = json.loads(cleaned)
    except json.JSONDecodeError as e:
        lines = text.splitlines()
        context = lines[e.lineno-1] if e.lineno <= len(lines) else ''
        raise ValueError(f'{source}: {e}\n  {context}\n  {" "*(e.colno-1)}^') from e
    if verbose:
        print(f'  [寬鬆解析] {source}')
    return result

def read_list(path):
    paths = parse_json(path.read_text(encoding='utf-8-sig'), str(path), True)
    if not isinstance(paths,list) or not all(isinstance(x,str) for x in paths):
        raise ValueError('僅支援字串路徑陣列格式的 modList.json')
    return paths

def scan(path, keep=False):
    paths = read_list(path)
    result=[]; errors=0; seen=set()
    for i,x in enumerate(paths,1):
        p=path.parent/x
        print(f'[{i}/{len(paths)}] {p}', flush=True)
        try:
            d=p.read_bytes()
            n,v=info(d,str(p),True)
            if n in seen:
                raise ValueError(f'清單內模組名稱重複：{n}')
            seen.add(n)
            print(f'  [OK] {n} | {v}')
            if keep: result.append(d)
        except Exception as e:
            errors+=1
            print(f'  [ERROR] {p}: {e}')
    print(f'總計：{len(paths)}，正常：{len(paths)-errors}，錯誤：{errors}')
    if errors: raise ValueError('清單檢查失敗，HTML 未修改')
    return result

def info(data, source="內嵌模組", verbose=False):
    target = io.BytesIO(data) if isinstance(data, bytes) else data
    with zipfile.ZipFile(target) as z:
        names = [n for n in z.namelist() if n == 'boot.json' or n == './boot.json']
        if len(names) != 1: raise ValueError('ZIP 缺少唯一根目錄 boot.json')
        b = parse_json(z.read(names[0]).decode('utf-8-sig'), f'{source}!/{names[0]}', verbose)
    if not isinstance(b,dict): raise ValueError('boot.json 不是物件')
    if not isinstance(b.get('name'), str) or not b['name'].strip(): raise ValueError('boot.json 缺少 name')
    return b['name'], str(b.get('version','?'))

def shortcut_lines(items, width):
    lines=[]; line=''
    for key, action in items:
        item=f'[{key}] {action}'
        candidate=line+'    '+item if line else item
        if line and cells(candidate)>width:
            lines.append(line); line=item
        else: line=candidate
    if line: lines.append(line)
    return lines

SELECT_KEYS=[('↑↓','移動'),('PgUp/PgDn','翻頁'),('Space','勾選'),
             ('A','全選'),('I','反選'),('N','取消全選'),('/','搜尋'),
             ('C','清除搜尋'),('Enter','確認'),('Q/Esc','返回')]

def choose_entries(entries, title, default_all=False):
    import curses, unicodedata
    valid={i for i,e in enumerate(entries) if e[4] is None}
    selected=set(valid) if default_all else set()
    def ui(st):
        curses.curs_set(0)
        st.keypad(True)
        accent,active,good=palette(); mouse_on()
        root=st
        query=''; pos=0; top=0
        def put(y,x,t,attr=0):
            h,w=st.getmaxyx()
            if y<0 or y>=h or x>=w-1: return
            out=''; used=0
            for c in str(t):
                if not c.isprintable(): c=' '
                k=0 if unicodedata.combining(c) else (2 if unicodedata.east_asian_width(c) in ('W','F') else 1)
                if used+k>w-x-2: break
                out+=c; used+=k
            try: st.addstr(y,x,out,attr)
            except curses.error: pass
        while True:
            st=panel(root,title,ratio=(.94,.96))
            h,w=st.getmaxyx()
            hints=shortcut_lines(SELECT_KEYS,w-4)
            if h<max(11,len(hints)+8) or w<25:
                put(0,0,'Enlarge terminal / Q')
                st.refresh()
                if st.getch() in (ord('q'),ord('Q'),27): return None
                continue
            visible=[i for i,e in enumerate(entries) if query.casefold() in ' '.join(map(str,e[:3])).casefold()]
            pos=max(0,min(pos,len(visible)-1)); rows=h-7-len(hints)
            top=max(0,min(top,pos,max(0,len(visible)-rows)))
            if pos>=top+rows: top=pos-rows+1
            size=sum(entries[i][3] for i in selected)
            b64=sum(4*((entries[i][3]+2)//3) for i in selected)
            put(1,2,'DoL Embed v0.1.20',accent|curses.A_BOLD)
            put(2,2,f'已選 {len(selected)}/{len(entries)} | ZIP {size/1048576:.1f} MiB | Base64 {b64/1048576:.1f} MiB')
            put(3,2,f'搜尋: {query} | 顯示 {len(visible)} | 錯誤 {len(entries)-len(valid)}')
            put(4,2,"選取  模組名稱" if w<65 else "選取  模組名稱"+" "*max(1,w-43)+"版本          ZIP",accent)
            for y,i in enumerate(visible[top:top+rows],5):
                p,n,v,z,err=entries[i]
                mark='!' if err else ('x' if i in selected else ' ')
                attr=active if y-5+top==pos else (good if i in selected else 0)
                draw(st,y,2,'',w-4,attr,True)
                if w>=65:
                    draw(st,y,2,f'[{mark}]',4,attr); draw(st,y,7,n,w-36,attr)
                    draw(st,y,w-28,v,15,attr); draw(st,y,w-12,f'{z/1048576:7.2f}M',10,attr)
                else: draw(st,y,2,f'[{mark}] {n} {v} {z/1048576:.1f}M',w-4,attr)
            if visible:
                e=entries[visible[pos]]
                put(h-2-len(hints),2,e[4] or str(e[0]))
            for j,line in enumerate(hints):
                put(h-1-len(hints)+j,2,line,accent)
            root.noutrefresh(); st.noutrefresh(); curses.doupdate(); k=root.getch()
            if k in (27,ord('q'),ord('Q')): return None
            if k==curses.KEY_UP: pos-=1
            elif k==curses.KEY_DOWN: pos+=1
            elif k==curses.KEY_PPAGE: pos-=rows
            elif k==curses.KEY_NPAGE: pos+=rows
            elif k==curses.KEY_HOME: pos=0
            elif k==curses.KEY_END: pos=len(visible)-1
            elif k==curses.KEY_MOUSE:
                try:
                    _,x,y,_,state=curses.getmouse(); by,bx=st.getbegyx(); j=y-by-5
                    if 0<=j<rows and top+j<len(visible) and 1<=x-bx<w-1:
                        pos=top+j; i=visible[pos]
                        if i in valid and state & curses.BUTTON1_CLICKED: selected.symmetric_difference_update({i})
                except curses.error: pass
            elif k==32 and visible:
                i=visible[pos]
                if i in valid: selected.symmetric_difference_update({i})
            elif k in (ord('a'),ord('A')): selected.update(valid)
            elif k in (ord('i'),ord('I')): selected.symmetric_difference_update(valid)
            elif k in (ord('n'),ord('N')): selected.clear()
            elif k in (ord('c'),ord('C')): query=''; pos=top=0
            elif k==ord('/'):
                st.move(h-2,2); st.clrtoeol(); put(h-2,2,'Search: '); st.move(h-2,10); st.refresh()
                curses.echo(); curses.curs_set(1)
                try: query=st.getstr(h-2,10,max(1,w-12)).decode('utf-8','replace')
                finally: curses.noecho(); curses.curs_set(0)
                pos=top=0
            elif k in (10,13,curses.KEY_ENTER): return sorted(selected)
    return curses.wrapper(ui)

def select_mods(path):
    import curses
    import unicodedata
    entries=[]
    for i,x in enumerate(read_list(path),1):
        p=path.parent/x
        try:
            n,v=info(p,str(p),True)
            entries.append((p,n,v,p.stat().st_size,None))
        except Exception as e:
            entries.append((p,x,'?',0,str(e)))
        print(f'[{i}] {x}',flush=True)
    chosen=choose_entries(entries, "整合模組", True)
    if not chosen:
        print('未選擇模組或已取消，HTML 未修改'); return None
    result=[]; seen=set()
    for i in chosen:
        p,n,v,size,err=entries[i]
        d=p.read_bytes(); actual=info(d,str(p),True)
        if actual!=(n,v) or len(d)!=size: raise ValueError(f'選擇後檔案已變更：{p}')
        if n in seen: raise ValueError(f'選中模組名稱重複：{n}')
        seen.add(n); result.append(d)
    return result

def load(p):
    raw=p.read_bytes(); matches=list(PAT.finditer(raw))
    if len(matches)!=1: raise ValueError(f'找到 {len(matches)} 個可識別的內嵌資料區；為安全起見停止。需要實際 HTML 樣本確認格式。')
    m=matches[0]; a=parse_json(m[2].decode("utf-8"),str(p)+" 內嵌資料",True); mods=[]
    if not isinstance(a,list): raise ValueError('資料不是陣列')
    for idx,s in enumerate(a,1):
        if not isinstance(s,str): raise ValueError('未知內嵌項目格式')
        d=base64.b64decode(s,validate=True); info(d,f"內嵌模組 #{idx}",True); mods.append(d)
    return raw,m,mods

def listing(mods):
    for i,d in enumerate(mods,1):
        n,v=info(d); print(f'{i:3}. {n} | {v} | {len(d)/1048576:.2f} MiB')
    print(f'共 {len(mods)} 個模組')

def backup(p):
    b=p.with_name(p.name+'.'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.bak'); shutil.copy2(p,b); print('備份：',b); return b

def atomic(p,data):
    fd,t=tempfile.mkstemp(dir=p.parent,prefix='.dol-');
    try:
        with os.fdopen(fd,'wb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(t,p)
    finally:
        if os.path.exists(t): os.unlink(t)

def save(p,raw,m,mods):
    a=json.dumps([base64.b64encode(d).decode('ascii') for d in mods],separators=(',',':')).encode()
    out=raw[:m.start(2)]+a+raw[m.end(2):]
    if out==raw: print('沒有變更'); return
    if p.read_bytes()!=raw: raise ValueError('HTML 已被其他程式修改，停止')
    backup(p); atomic(p,out); print('已更新：',p)

def merge(old,new,only_update=False, chooser=None):
    result=list(old); policy=None
    for d in new:
        n,v=info(d); hits=[i for i,x in enumerate(result) if info(x)[0]==n]
        if len(hits)>1: raise ValueError(f'原有模組名稱重複：{n}')
        if not hits:
            if only_update: raise ValueError(f'未找到已內嵌模組：{n}')
            result.append(d); print('新增：',n,v); continue
        i=hits[0]
        if result[i]==d: print('完全相同，略過：',n); continue
        choice=policy
        while choice not in ('y','n','a','s','q'):
            choice=chooser(n,info(result[i])[1],v) if chooser else input(f'{n}: {info(result[i])[1]} → {v}；替換 y / 略過 n / 全替換 a / 全略過 s / 取消 q：').strip().lower()
        if choice=='q': raise ValueError('使用者取消，HTML 未修改')
        if choice in ('a','s'): policy=choice
        if choice in ('y','a'): result[i]=d
    return result

def export_subdir(value):
    # 子目錄必須留在匯出根目錄內；允許 . 代表根目錄。
    path=Path(value)
    if not str(value).strip() or path.is_absolute() or '..' in path.parts or '\\' in str(value) or re.match(r'^[A-Za-z]:',str(value)):
        raise ValueError('ZIP 子目錄必須為根目錄內的相對路徑，不可使用 .. 或絕對路徑')
    if path.parts and path.parts[0]=='modList.json':
        raise ValueError('ZIP 子目錄不可與 modList.json 衝突')
    return path


def export_root(html,value):
    candidate=Path(value).expanduser()
    return candidate if candidate.is_absolute() else html.resolve().parent/candidate


def export(mods,folder,subdir='mod'):
    subdir=export_subdir(subdir)
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=False); paths=[]
    target=folder/subdir
    target.mkdir(parents=True,exist_ok=True)
    for i,d in enumerate(mods,1):
        n,v=info(d); safe=re.sub(r'[^\w.-]','_',n)[:80]; name=f'{i:03d}-{safe}.zip'
        (target/name).write_bytes(d); paths.append('./'+(subdir/name).as_posix())
    (folder/'modList.json').write_text(json.dumps(paths,ensure_ascii=False,indent=2),encoding='utf-8')
    print('已匯出：',folder); print('ZIP 子目錄：',subdir); print('模組數量：',len(paths))

def palette():
    import curses
    if curses.has_colors():
        curses.start_color()
        for i,fg,bg in [(1,curses.COLOR_CYAN,curses.COLOR_BLACK),(2,curses.COLOR_BLACK,curses.COLOR_CYAN),(3,curses.COLOR_GREEN,curses.COLOR_BLACK)]:
            curses.init_pair(i,fg,bg)
        return curses.color_pair(1),curses.color_pair(2),curses.color_pair(3)
    return curses.A_BOLD,curses.A_REVERSE,curses.A_BOLD

def cells(t):
    import unicodedata
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in ('W','F') else 1 for c in t)

def draw(st,y,x,t,width,attr=0,pad=False):
    import curses
    h,w=st.getmaxyx(); width=min(width,w-x-1)
    if not 0<=y<h or x<0 or width<=0: return
    out=''
    for c in str(t):
        c=c if c.isprintable() else ' '
        if cells(out+c)>width: break
        out+=c
    if pad: out+=' '*(width-cells(out))
    try: st.addstr(y,x,out,attr)
    except curses.error: pass

def proportional_size(h,w,hr,wr):
    return max(1,min(h-2,round(h*hr))),max(1,min(w-2,round(w*wr)))

def panel(st,title,height=None,width=None,ratio=None):
    import curses
    h,w=st.getmaxyx()
    bg=0
    if curses.has_colors():
        curses.init_pair(5,curses.COLOR_WHITE,curses.COLOR_BLACK)
        bg=curses.color_pair(5)
    st.bkgd(" ",bg); st.erase()
    hh,ww=proportional_size(h,w,*ratio) if ratio else (min(h-2,height),min(w-2,width))
    if hh<5 or ww<12: return st
    win=st.derwin(hh,ww,(h-hh)//2,(w-ww)//2)
    win.bkgd(" ",bg); win.erase(); win.box(); draw(win,0,2,' '+title+' ',ww-4)
    return win

def frame(st,title):
    import curses
    h,w=st.getmaxyx(); st.erase()
    if h>=5 and w>=12:
        st.box(); draw(st,0,2,' '+title+' ',w-4,curses.A_BOLD)
        st.hline(h-3,1,curses.ACS_HLINE,w-2)
    return h,w

def mouse_on():
    import curses
    try: curses.mousemask(curses.ALL_MOUSE_EVENTS)
    except curses.error: pass

def detail_rows(detail, width):
    # 固定說明、實際狀態及操作提示分開；依顯示寬度換行。
    rows=[]
    def add(text, style='normal'):
        rows.extend((line,style) for line in wrap_log([text],max(1,width)))
    def section(title):
        add('', 'gap'); add(title,'heading'); rows.append(('', 'rule'))
    add(detail['title'],'heading')
    rows.append(('', 'rule'))
    add(detail['description'])
    section('目前檔案配置')
    for label,path in detail['paths']:
        add(label,'label')
        add(str(path))
        try: exists=path.is_file()
        except OSError: exists=False
        add('狀態：存在' if exists else '狀態：不存在','good' if exists else 'bad')
    section('功能說明')
    for line in detail['notes']: add('• '+line,'warning' if line.startswith('⚠') else 'normal')
    add('', 'gap'); add('[Enter] '+detail['action'],'heading')
    return rows

def render_details(win,x,y,width,bottom,detail,accent,good):
    import curses
    bad=curses.A_BOLD
    if curses.has_colors():
        curses.init_pair(4,curses.COLOR_RED,curses.COLOR_BLACK)
        bad=curses.color_pair(4)
    warning=curses.A_BOLD
    if curses.has_colors():
        curses.init_pair(6,curses.COLOR_YELLOW,curses.COLOR_BLACK); warning|=curses.color_pair(6)
    styles={'warning':warning,'heading':accent|curses.A_BOLD,'label':curses.A_DIM,'good':good,'bad':bad}
    rows=detail_rows(detail,width)
    room=max(0,bottom-y)
    if len(rows)>room: rows=[r for r in rows if r[1]!='gap']
    if len(rows)>room and room:
        rows=rows[:max(0,room-2)]+[('…','label'),rows[-1]] if room>=2 else [rows[-1]]
    for j,(line,style) in enumerate(rows):
        if style=='rule':
            try: win.hline(y+j,x,curses.ACS_HLINE,width,curses.A_DIM)
            except curses.error: pass
        else: draw(win,y+j,x,line,width,styles.get(style,0))

def menu_choice(title, options, details=None):
    import curses
    def run(st):
        st.keypad(True); accent,active,good=palette(); mouse_on()
        try: curses.curs_set(0)
        except curses.error: pass
        pos=0; top=0
        while True:
            h,w=st.getmaxyx()
            if h<9 or w<24:
                st.erase(); draw(st,0,0,'Resize / Esc',w-1); st.refresh()
                if st.getch()==27: return None
                continue
            win=panel(st,title,ratio=(.85,.90)) if details is not None else panel(st,title,min(30,max(10,len(options)*2+6)),66)
            hh,ww=win.getmaxyx()
            wide=details is not None and ww>=76
            keys=[('↑↓','選擇'),('Enter','確認'),('Esc','返回')]
            if details is not None: keys.insert(2,('?','完整說明'))
            hints=shortcut_lines(keys,ww-4)
            bottom=hh-1-len(hints)
            stacked=details is not None and not wide and bottom>=len(options)+10
            step=1 if details is not None and not wide else (max(1,min(4,(hh-6)//max(1,len(options)))) if details is not None else (2 if hh>=len(options)*2+5 else 1))
            rows=max(1,(bottom-3)//step)
            if stacked: rows=len(options)
            elif details is not None and not wide and rows>=4: rows-=2
            top=max(0,min(top,pos)); top=max(top,pos-rows+1)
            left=int(ww*.40) if wide else ww-4
            draw(win,1,2,'選擇功能',left-2,accent|curses.A_BOLD)
            for j,i in enumerate(range(top,min(len(options),top+rows))):
                draw(win,3+j*step,2,(' > ' if i==pos else '   ')+options[i],left-3,active|curses.A_BOLD if i==pos else 0,True)
            if wide:
                win.vline(2,left,curses.ACS_VLINE,hh-5)
                render_details(win,left+2,3,ww-left-4,bottom-1,details[pos],accent,good)
            elif stacked:
                y=3+len(options)
                win.hline(y,2,curses.ACS_HLINE,ww-4)
                d=details[pos]
                lines=[d['title'],d['description']]+['• '+n for n in d['notes']]
                wrapped=wrap_log(lines,ww-4)
                room=bottom-y-1
                if len(wrapped)>room: wrapped=wrapped[:max(0,room-1)]+['[?] 查看完整說明']
                for j,line in enumerate(wrapped): draw(win,y+1+j,2,line,ww-4,accent if j==0 else 0)
            elif details is not None and bottom-3-rows>=2:
                draw(win,bottom-2,2,details[pos]['description'],ww-4,accent)
                draw(win,bottom-1,2,'[?] 查看完整說明',ww-4,accent)
            for j,line in enumerate(hints): draw(win,hh-1-len(hints)+j,2,line,ww-4,accent)
            st.noutrefresh(); win.noutrefresh(); curses.doupdate(); k=st.getch()
            if k in (27,ord('q'),ord('Q')): return None
            if k==curses.KEY_UP: pos=(pos-1)%len(options)
            elif k==curses.KEY_DOWN: pos=(pos+1)%len(options)
            elif k==curses.KEY_PPAGE: pos=max(0,pos-rows)
            elif k==curses.KEY_NPAGE: pos=min(len(options)-1,pos+rows)
            elif k in (10,13,curses.KEY_ENTER): return pos
            elif k==ord('?') and details is not None:
                d=details[pos]
                # 在同一 curses 工作階段顯示可捲動的完整說明。
                offset=0
                while True:
                    dv=panel(st,d['title']+' | 完整說明',ratio=(.94,.96))
                    dh,dw=dv.getmaxyx()
                    dhints=shortcut_lines([('↑↓','捲動'),('PgUp/PgDn','翻頁'),('Enter/Esc/?','返回')],max(1,dw-4))
                    capacity=max(0,dh-2-len(dhints))
                    data=detail_rows(d,max(1,dw-4))
                    offset=max(0,min(offset,max(0,len(data)-capacity)))
                    for j,(line,style) in enumerate(data[offset:offset+capacity]):
                        if style=='rule':
                            if dw>=5: dv.hline(j+1,2,curses.ACS_HLINE,dw-4)
                        else: draw(dv,j+1,2,line,dw-4,accent if style=='heading' else good if style=='good' else curses.A_BOLD if style=='bad' else 0)
                    for j,line in enumerate(dhints): draw(dv,dh-1-len(dhints)+j,2,line,dw-4,accent)
                    st.noutrefresh(); dv.noutrefresh(); curses.doupdate(); dk=st.getch()
                    if dk in (27,10,13,ord('?'),ord('q'),curses.KEY_ENTER): break
                    if dk==curses.KEY_UP: offset-=1
                    elif dk==curses.KEY_DOWN: offset+=1
                    elif dk==curses.KEY_PPAGE: offset-=max(1,capacity)
                    elif dk==curses.KEY_NPAGE: offset+=max(1,capacity)
                    elif dk==curses.KEY_HOME: offset=0
                    elif dk==curses.KEY_END: offset=len(data)
            elif k==curses.KEY_MOUSE:
                try:
                    _,x,y,_,state=curses.getmouse(); by,bx=win.getbegyx(); j=(y-by-3)//step
                    if 2<=x-bx<left and y-by>=3 and 0<=j<rows and top+j<len(options):
                        pos=top+j
                        if state & (curses.BUTTON1_CLICKED|curses.BUTTON1_DOUBLE_CLICKED): return pos
                except curses.error: pass
            elif details is not None and 48<=k<=57:
                for i,o in enumerate(options):
                    if o.startswith(chr(k)+'.'): return i
    return curses.wrapper(run)

def confirm(title):
    return menu_choice(title,['取消','確定'])==1

def conflict(n,old,new):
    i=menu_choice(f'{n}: {old} → {new}',['替換','略過','全部替換','全部略過','取消整合'])
    return 'q' if i is None else 'ynasq'[i]

def path_prompt(title,default=''):
    import curses
    def run(st):
        root=st; st=panel(root,title,10,88); h,w=st.getmaxyx(); palette()
        st.addnstr(2,2,'預設: '+default,max(1,w-4)); st.addnstr(4,2,'路徑 (空白使用預設):',max(1,w-4))
        curses.echo(); curses.curs_set(1)
        try: return st.getstr(5,2,max(1,w-4)).decode('utf-8').strip() or default
        finally: curses.noecho()
    return curses.wrapper(run)

def default_export_path(html, prefix):
    # 預設與遊戲 HTML 同目錄，避免覆蓋既有匯出。
    base=html.resolve().parent / (prefix+'_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
    dest=base; i=1
    while os.path.lexists(dest):
        dest=base.with_name(f'{base.name}_{i:02d}'); i+=1
    return dest


def export_destination(html, prefix, title):
    import curses
    dest=default_export_path(html,prefix); subdir=Path('mod')
    def run(st):
        st.keypad(True); accent,active,_=palette(); pos=0
        labels=['確認匯出','修改根目錄','修改子目錄','取消']
        try: curses.curs_set(0)
        except curses.error: pass
        while True:
            win=panel(st,title,18,100); h,w=win.getmaxyx()
            if h<10 or w<24:
                st.erase(); draw(st,0,0,'Resize / Esc',w-1); st.refresh()
                if st.getch()==27: return 3
                continue
            draw(win,1,2,'匯出根目錄',w-4,accent|curses.A_BOLD)
            rootlines=wrap_log([str(dest)],w-4)[:max(1,(h-8)//2)]
            for j,line in enumerate(rootlines): draw(win,2+j,2,line,w-4)
            y=2+len(rootlines)
            draw(win,y,2,'ZIP 存放子目錄',w-4,accent|curses.A_BOLD)
            for j,line in enumerate(wrap_log([str(subdir)],w-4)[:max(1,h-5-y)]): draw(win,y+1+j,2,line,w-4)
            draw(win,h-5,2,'modList.json 固定存放於根目錄',w-4)
            if w>=56:
                step=(w-4)//4
                for i,label in enumerate(labels): draw(win,h-3,2+i*step,label,step-1,active if i==pos else 0,True)
            else:
                draw(win,h-3,2,f'{pos+1}/4 {labels[pos]}',w-4,active,True)
            draw(win,h-2,2,'[←→] 選擇 [Enter] 確認 [Esc] 返回',w-4,accent)
            st.noutrefresh(); win.noutrefresh(); curses.doupdate(); k=st.getch()
            if k in (27,ord('q'),ord('Q')): return 3
            if k in (curses.KEY_LEFT,curses.KEY_UP): pos=(pos-1)%4
            elif k in (curses.KEY_RIGHT,curses.KEY_DOWN): pos=(pos+1)%4
            elif k in (10,13,curses.KEY_ENTER): return pos
    while True:
        choice=curses.wrapper(run)
        if choice==3: return None
        if choice==0:
            if not os.path.lexists(dest): return dest,subdir
            result_view(['資料夾已存在：'+str(dest),'請修改路徑，避免覆蓋。'], '匯出位置')
        elif choice==1:
            value=path_prompt('修改根目錄（相對於 HTML 所在目錄）',str(dest))
            if value: dest=export_root(html,value)
        elif choice==2:
            value=path_prompt('修改 ZIP 子目錄（相對於匯出根目錄；. 為根目錄）',str(subdir))
            try: subdir=export_subdir(value)
            except ValueError as e: result_view([str(e)],'子目錄無效')


def browse_zip():
    folder=Path.cwd()
    while True:
        dirs=sorted((x for x in folder.iterdir() if x.is_dir()),key=lambda x:x.name.casefold())
        files=sorted((x for x in folder.iterdir() if x.is_file() and x.suffix.lower()=='.zip'),key=lambda x:x.name.casefold())
        paths=[folder.parent]+dirs+files
        i=menu_choice(str(folder),['../']+[x.name+'/' for x in dirs]+[x.name for x in files])
        if i is None: return None
        if paths[i].is_dir(): folder=paths[i]
        else: return paths[i]

def embedded_entries(mods):
    return [(f'內嵌 #{i+1}',*info(d),len(d),None) for i,d in enumerate(mods)]

def reverse_candidates(path, mods):
    # 只讀取外部 ZIP 的中繼資料，不載入完整 ZIP。
    names=set(); errors=0
    for x in read_list(path):
        p=path.parent/x
        try:
            n,v=info(p,str(p),True)
            names.add(n)
        except Exception as e:
            errors+=1
            print(f'[ERROR] 略過 {p}: {e}')
    ids=[i for i,d in enumerate(mods) if info(d)[0] in names]
    print(f'總計：有效清單名稱 {len(names)}，無效項目 {errors}，符合移除條件 {len(ids)}，清單外保留 {len(mods)-len(ids)}')
    return ids

def reverse_remove(p,raw,m,mods,ids):
    ids=set(ids)
    if not ids:
        print('沒有選中模組，HTML 未修改'); return
    remaining=[d for i,d in enumerate(mods) if i not in ids]
    save(p,raw,m,remaining)
    print(f'已移除 {len(ids)} 個模組，保留 {len(remaining)} 個模組；未匯出 ZIP，未修改 modList。')

def update_candidates(path, mods):
    old={}
    for d in mods:
        n,v=info(d); old.setdefault(n,[]).append(v)
    entries=[]
    for x in read_list(path):
        p=path.parent/x
        try:
            n,v=info(p,str(p)); size=p.stat().st_size
            if n in old:
                err=None if len(old[n])==1 else '內嵌名稱重複'
                entries.append((p,n,f'{old[n][0]} → {v}',size,err))
        except Exception as e: entries.append((p,x,'?',0,str(e)))
    chosen=choose_entries(entries,'選擇更新模組')
    result=[]; seen=set()
    for i in chosen or []:
        p,n,v,size,err=entries[i]; d=p.read_bytes(); actual=info(d,str(p))
        if actual[0]!=n or len(d)!=size or v!=f'{old[n][0]} → {actual[1]}': raise ValueError(f'檔案已變更：{p}')
        if n in seen: raise ValueError(f'選中名稱重複：{n}')
        seen.add(n); result.append(d)
    return result

def wrap_log(lines, width):
    result=[]
    for line in lines:
        part=''; used=0
        for c in line.expandtabs(4):
            n=cells(c)
            if part and used+n>width:
                result.append(part); part=''; used=0
            part+=c; used+=n
        result.append(part)
    return result

GUIDE = [
('工具簡介', """DoL Embed 用於管理 Degrees of Lewdity 內嵌模組，可整合外部 ZIP、管理、更新、移除及匯出內嵌模組。
無參數啟動進入互動模式（UI）；亦可使用快速指令（CLI）。
本工具不安裝 ModLoader，不修改遊戲原始程式碼或 ModLoader 核心。"""),
('使用前準備與檔案配置', """請準備一個至少已整合 ModLoader 的遊戲 HTML 本體。
預設：Degrees of Lewdity.html、modList.json。
其他檔名或位置可由主選單 8 設定。

# 基本配置
遊戲資料夾/
├── {SCRIPT_NAME}
├── Degrees of Lewdity.html
├── modList.json
├── GameOriginalImagePack-0.5.12.13.mod.zip
└── ModI18N-0.5.12.13-chs-1.0.1a.mod.zip

modList.json：
[
  "./GameOriginalImagePack-0.5.12.13.mod.zip",
  "./ModI18N-0.5.12.13-chs-1.0.1a.mod.zip"
]

# 分類目錄配置
遊戲資料夾/
├── {SCRIPT_NAME}
├── Degrees of Lewdity.html
├── modList.json
└── mod/
    ├── 圖片資源/
    │   └── GameOriginalImagePack-0.5.12.13.mod.zip
    └── 中文翻譯/
        └── ModI18N-0.5.12.13-chs-1.0.1a.mod.zip

modList.json：
[
  "./mod/圖片資源/GameOriginalImagePack-0.5.12.13.mod.zip",
  "./mod/中文翻譯/ModI18N-0.5.12.13-chs-1.0.1a.mod.zip"
]

以上僅為範例，模組、版本及資料夾名稱均非必要條件。
預設檔案從終端工作目錄尋找，而非腳本所在目錄。建議先進入遊戲資料夾再執行。"""),
('modList.json 模組清單', """清單用於檢查、整合、更新及反向移除。
# 格式規則
最外層為 JSON 陣列，每項為雙引號包圍的 ZIP 路徑字串，以逗號分隔。
支援中文、空格、多層子目錄；使用 / 分隔路徑，建議以 ./ 開頭。
ZIP 不需解壓縮；排列順序遵循模組作者要求。
# 路徑相容性
建議 ZIP 位於清單所在目錄或其子目錄。
./模組.zip、./mod/模組.zip、./mod/分類/模組.zip：推薦。
mod/模組.zip：建議補上 ./；絕對路徑不推薦。
! 請勿在 modList.json 使用 ../ 指向上層目錄，ModLoader 可能錯誤解析。
# 寬鬆解析
本工具支援 UTF-8 BOM、單行及多行註解、尾隨逗號；為相容 ModLoader 仍建議標準 JSON。
# 模組識別
以 ZIP 根目錄 boot.json 的 name 識別模組，而非 ZIP 檔名；同名即視為同一模組，不限制版本。"""),
('路徑設定與匯出格式', """# 相對路徑基準
遊戲 HTML、modList.json：終端工作目錄。
清單內 ZIP：清單所在目錄。
匯出根目錄：HTML 所在目錄。
匯出 ZIP 子目錄：匯出根目錄。
工具自身的 HTML、清單及匯出根目錄設定可使用 ../，但不要寫入 ModLoader 清單。
# 匯出格式
export_時間戳/
├── modList.json
└── mod/
    ├── 001-GameOriginalImagePack.zip
    └── 002-ModI18N.zip
清單使用 ./mod/ 開頭的相對路徑。ZIP 依順序及內部名稱重新命名，不修改內容。
可自訂根目錄及 ZIP 子目錄，預設 mod；指定 . 則直接放根目錄。子目錄不得為絕對路徑或包含 ..。
預設根目錄重名追加流水號；手動指定既有目錄拒絕覆蓋。"""),
('功能介紹', """# 1. 整合模組
依清單檢查及選擇有效模組，預設全選；同名可選擇覆蓋，保留其他內嵌模組。
# 2. 管理已內嵌模組
查看名稱及版本、搜尋、多選、批次移除及選擇性匯出。
# 3. 更新指定模組
從清單或手動指定 ZIP 替換同名模組，允許同版本及降級。
# 4. 匯出全部
匯出所有內嵌 ZIP 及清單，不修改 HTML。
# 5. 反向移除
依清單內部名稱比對，UI 預設全選符合項目，可取消勾選；無效 ZIP 略過。保留清單外模組，不刪除外部 ZIP、不修改清單、不額外匯出。
# 6. 還原備份
還原先前 HTML，還原前備份目前 HTML。
# 7. 檢查模組清單
檢查 ZIP 與 boot.json，提供詳細紀錄及統計，不修改 HTML。
# 8. 設定 HTML / modList
指定相對或絕對路徑，設定僅本次執行有效。
# 9. 使用說明
查看本指南。"""),
('安全機制與注意事項', """# 自動備份
修改 HTML 前自動備份，可透過還原功能恢復。完整 HTML 備份可能占用大量空間，請定期整理。
# 模組基本檢查
檢查 ZIP 是否存在、可開啟、根目錄 boot.json 是否可讀及名稱是否有效，並檢查清單重複名稱。
基本檢查通過不代表模組可正常運作；不執行完整 ZIP CRC 驗證、相依性檢查或程式碼及衝突修復。
# 記憶體與檔案大小
! 重要注意事項
內嵌模組以 Base64 格式存放於 HTML，會增加遊戲本體大小。
! Base64 編碼後的資料大小約為原始 ZIP 的 1.33 倍。
實際載入及處理時可能占用更多記憶體。
! 不建議將大量圖片資源、美化模組及服裝資源包全部內嵌至遊戲本體。
若遊戲 HTML 過大，可能造成以下問題：
• 遊戲啟動時間增加。
• 瀏覽器記憶體占用過高。
!! • 遊戲頁面無法正常載入。
!! • 瀏覽器因記憶體不足而終止頁面。
• 整合及備份操作耗時增加。
# 建議做法
依裝置效能選擇內嵌模組，其餘可透過 ModLoader 其他載入方式使用。
! 成功整合不代表遊戲一定能正常載入。
# 原始檔案保護
整合、更新及移除不修改原始 modList 或外部 ZIP，不主動停用其他模組來源。"""),
('操作方式與快速指令', """# 互動模式
{SCRIPT_COMMAND}
↑↓ 移動；←→ 切換操作；Enter 確認；Space 勾選；A 全選；I 反選；N 取消全選；/ 搜尋；C 清除搜尋；PgUp/PgDn 翻頁；Home/End 首尾；? 主選單完整功能說明；Esc 返回。
各介面以畫面快捷鍵提示為準。
# 指令模式
{SCRIPT_COMMAND} --help
{SCRIPT_COMMAND} merge --help
list：列出內嵌模組；check：檢查清單；merge：整合；update：更新；remove：移除；extract：匯出；reverse：反向移除；restore：還原；help：完整使用說明。
# 範例（接在 {SCRIPT_COMMAND} 後）
list
check
merge
--html 遊戲.html list
merge custom_modList.json
extract
extract export --subdir mod
reverse
help
--html 必須放在子指令之前；其他參數請查看各子指令 --help。""")
]
# 僅替換指定佔位符，保留 JSON 範例及其他說明原文。
GUIDE = [(title, body.replace("{SCRIPT_NAME}", SCRIPT_NAME).replace("{SCRIPT_COMMAND}", SCRIPT_COMMAND))
         for title, body in GUIDE]

def guide_lines(body):
    for line in body.splitlines():
        style='normal'
        for prefix,kind in [('!! ','bad'),('! ','warning'),('# ','heading')]:
            if line.startswith(prefix):
                line=line[len(prefix):]; style=kind; break
        yield line,style

def print_guide():
    for i,(title,body) in enumerate(GUIDE,1):
        print(f'\n{i}. {title}\n'+'='*32)
        for line,style in guide_lines(body):
            print(('重要：' if style=='warning' else '警告：' if style=='bad' else '')+line)

def guide_menu():
    while True:
        i=menu_choice('使用說明',[f'{i}. {title}' for i,(title,_) in enumerate(GUIDE,1)])
        if i is None: return
        title,body=GUIDE[i]
        result_view(list(guide_lines(body)),title,styled=True,start_at_end=False)

def result_view(lines, title='操作紀錄', styled=False, *, start_at_end=True):
    import curses
    def run(st):
        st.keypad(True); accent,_,good=palette(); top=None if start_at_end else 0
        bad=curses.A_BOLD
        if curses.has_colors():
            curses.init_pair(4,curses.COLOR_RED,curses.COLOR_BLACK); bad=curses.color_pair(4)
        while True:
            win=panel(st,title,ratio=(.94,.96)); h,w=win.getmaxyx()
            hints=shortcut_lines([('↑↓','捲動'),('PgUp/PgDn','翻頁'),('Home/End','首尾'),('Enter/Esc','返回')],max(1,w-4))
            if h<5+len(hints) or w<16:
                draw(win,0,0,'Resize / Esc',w-1); win.refresh()
                if st.getch() in (27,10,13,ord('q')): return
                continue
            rows=max(1,h-3-len(hints)); wrapped=([(part,style) for line,style in lines for part in wrap_log([line],max(1,w-4))] if styled else wrap_log(lines,max(1,w-4)))
            if top is None: top=max(0,len(wrapped)-rows)
            top=max(0,min(top,max(0,len(wrapped)-rows)))
            for j,line in enumerate(wrapped[top:top+rows]):
                if styled:
                    line,style=line
                    warning=curses.A_BOLD
                    if curses.has_colors():
                        curses.init_pair(6,curses.COLOR_YELLOW,curses.COLOR_BLACK); warning|=curses.color_pair(6)
                    draw(win,j+1,2,line,w-4,{'heading':accent|curses.A_BOLD,'warning':warning,'bad':bad|curses.A_BOLD}.get(style,0)); continue
                attr=bad if '[ERROR]' in line or line.startswith('停止：') else good if '[OK]' in line else accent if '[寬鬆解析]' in line or line.startswith('總計：') else 0
                draw(win,j+1,2,line,w-4,attr)
            draw(win,h-2-len(hints),2,f'{top+1}–{min(top+rows,len(wrapped))} / {len(wrapped)} 行',w-4,accent)
            for j,line in enumerate(hints): draw(win,h-1-len(hints)+j,2,line,w-4,accent)
            st.noutrefresh(); win.noutrefresh(); curses.doupdate(); k=st.getch()
            if k in (10,13,27,ord('q')): return
            if k==curses.KEY_UP: top-=1
            elif k==curses.KEY_DOWN: top+=1
            elif k==curses.KEY_PPAGE: top-=rows
            elif k==curses.KEY_NPAGE: top+=rows
            elif k==curses.KEY_HOME: top=0
            elif k==curses.KEY_END: top=len(wrapped)
    curses.wrapper(run)

def check_view(path):
    import curses, contextlib
    log=io.StringIO()
    def run(st):
        accent,_,_=palette()
        class Progress(io.StringIO):
            def write(self,t):
                n=log.write(t)
                if '\n' in t:
                    win=panel(st,'檢查模組清單 · 處理中',ratio=(.94,.96)); h,w=win.getmaxyx()
                    lines=wrap_log(log.getvalue().splitlines(),max(1,w-4))
                    for j,line in enumerate(lines[-max(1,h-3):]): draw(win,j+1,2,line,w-4)
                    draw(win,h-2,2,'正在檢查，請稍候…',w-4,accent)
                    st.noutrefresh(); win.noutrefresh(); curses.doupdate()
                return n
        try:
            with contextlib.redirect_stdout(Progress()): scan(path)
        except (Exception,KeyboardInterrupt) as e: print('停止：',e,file=log)
    curses.wrapper(run)
    result_view(log.getvalue().splitlines() or ['沒有紀錄'],'模組清單檢查結果')

def interactive(p):
    modlist=Path('modList.json')
    def get_list():
        nonlocal modlist
        if not modlist.is_file():
            modlist=Path(path_prompt('找不到清單，請指定路徑',str(modlist)))
        return modlist
    options=['1. 整合模組','2. 管理已內嵌模組','3. 更新指定模組','4. 匯出全部','5. 反向移除','6. 還原備份','7. 檢查模組清單','8. 設定 HTML / modList','9. 使用說明','0. 離開']
    while True:
        descriptions=['從清單選擇並內嵌 ZIP','查看、移除或匯出模組','比對名稱並替換版本','匯出 ZIP 與清單','依 modList 比對並移除內嵌模組','選擇歷史 HTML 備份','驗證 ZIP 與 boot.json','切換遊戲與清單路徑','檔案配置、清單格式及注意事項','結束管理工具']
        notes=[
            ['支援多選、搜尋及同名模組覆蓋','修改前自動備份','保留原始 modList','不修改 ModLoader 核心','⚠ 大型資源模組內嵌後可能導致瀏覽器記憶體不足'],
            ['可批次移除或選擇性匯出','移除前自動備份','匯出預設 ZIP 子目錄 mod，可自訂','清單使用 ./ 相對路徑','匯出不修改 HTML'],
            ['依模組內部名稱配對','允許同版本覆蓋及降版','修改前自動備份'],
            ['輸出獨立 ZIP 與 modList','預設 ZIP 子目錄 mod，可自訂','清單使用 ./ 相對路徑','不修改原始 HTML'],
            ['依內部名稱比對，不限制版本','支援選擇性及批次移除','保留清單以外的內嵌模組','修改前自動備份','不修改原始 modList 及 ZIP','不額外匯出模組'],
            ['選擇既有 HTML 備份','還原前備份目前 HTML'],
            ['檢查 ZIP 與 boot.json','保留詳細檢查紀錄','不修改 HTML'],
            ['設定僅在本次執行有效','不修改遊戲或模組清單'],
            ['章節式完整指南','包含記憶體與檔案大小警告'],
            ['結束工具，不修改檔案'],
        ]
        actions=['進入模組選擇','管理內嵌模組','選擇更新來源','指定匯出位置','進入反向移除清單','選擇備份','開始檢查','設定路徑','閱讀使用說明','離開工具']
        details=[dict(title=o,description=d,paths=[('遊戲 HTML',p),('模組清單',modlist)],notes=n,action=a) for o,d,n,a in zip(options,descriptions,notes,actions)]
        k=menu_choice('DoL Embed v0.1.20 | 主選單',options,details)
        if k is None or k==9: return
        if k==8:
            guide_menu(); continue
        if k==7:
            p=Path(path_prompt("遊戲 HTML",str(p))).resolve()
            modlist=Path(path_prompt("模組清單",str(modlist)))
            continue
        if k==6:
            try:
                check_view(get_list())
            except (Exception,KeyboardInterrupt) as e:
                result_view([f"停止：{e}"],"模組清單檢查結果")
            continue
        import contextlib
        class Log(io.StringIO):
            def write(self,t):
                sys.__stdout__.write(t); sys.__stdout__.flush()
                return super().write(t)
        log=Log()
        try:
            with contextlib.redirect_stdout(log):
                if k==5:
                    backups=sorted(p.parent.glob(p.name+'.*.bak'),reverse=True)
                    if not backups: print('沒有備份')
                    else:
                        i=menu_choice('選擇備份',[x.name for x in backups])
                        if i is not None and confirm(f'還原 {backups[i].name}？'):
                            raw,_,_=load(backups[i]); backup(p); atomic(p,raw); print('已還原')
                else:
                    raw,m,mods=load(p)
                    if k==0:
                        new=select_mods(get_list())
                        if new and confirm(f'整合 {len(new)} 個模組？'): save(p,raw,m,merge(mods,new,chooser=conflict))
                    elif k==1:
                        chosen=choose_entries(embedded_entries(mods),'管理已內嵌模組')
                        if chosen:
                            action=menu_choice(f'已選 {len(chosen)} 個模組',['移除選中','匯出選中'])
                            if action==0 and confirm(f'確定移除 {len(chosen)} 個模組？'):
                                ids=set(chosen); save(p,raw,m,[d for i,d in enumerate(mods) if i not in ids])
                            elif action==1:
                                dest=export_destination(p,'export_selected','匯出選中模組')
                                if dest: export([mods[i] for i in chosen],*dest)
                    elif k==2:
                        mode=menu_choice('更新來源',['從 modList 比對','瀏覽 ZIP 檔案'])
                        new=[]
                        if mode==0: new=update_candidates(get_list(),mods)
                        elif mode==1:
                            z=browse_zip()
                            if z: new=[z.read_bytes()]; info(new[0],str(z))
                        if new and confirm(f'更新 {len(new)} 個模組？'): save(p,raw,m,merge(mods,new,True,chooser=conflict))
                    elif k==3:
                        dest=export_destination(p,'export','匯出全部模組')
                        if dest: export(mods,*dest)
                    elif k==4:
                        ids=reverse_candidates(get_list(),mods)
                        if ids:
                            entries=embedded_entries(mods)
                            chosen=choose_entries([entries[i] for i in ids],'反向移除：選擇清單內模組',default_all=True)
                            if chosen and confirm(f'移除選中的 {len(chosen)} 個模組？保留其他內嵌模組。'):
                                reverse_remove(p,raw,m,mods,[ids[i] for i in chosen])
                        else: print('沒有符合條件的模組，HTML 未修改')
        except (Exception,KeyboardInterrupt) as e: print('停止：',e,file=log)
        finally:
            # 避免主選單持續保留大型 HTML 及 ZIP 資料。
            raw=m=mods=new=None
        # 結果保留在終端輸出；以選單確認返回。
        result_view(log.getvalue().splitlines() or ['沒有變更'])

def main():
    fmt=argparse.RawDescriptionHelpFormatter
    ap=argparse.ArgumentParser(
        description="DoL Embedded Mod Manager v0.1.20 — 內嵌模組管理工具（實驗性）。",
        formatter_class=fmt,
        epilog="""使用方式：
  無參數啟動：進入互動式 UI 主選單。
  help：閱讀完整使用指南。
  子指令 --help：查看該指令的參數、行為與範例。
  --html 必須放在子指令之前；也支援舊式 HTML 路徑在前的格式。

範例：
  %(prog)s
  %(prog)s list
  %(prog)s check modList.json
  %(prog)s merge --select
  %(prog)s --html game.html merge custom.json
  %(prog)s update mods/example.zip
  %(prog)s remove "Example Mod"
  %(prog)s extract
  %(prog)s extract exported_mods --subdir mods/core
  %(prog)s reverse modList.json
  %(prog)s restore game.html.20261129-143100-000000.bak

檔案與安全性：
  預設 HTML 與 modList 均相對於目前工作目錄。
  modList 內的 ZIP 路徑相對於該清單所在目錄。
  修改 HTML 前自動備份；不修改 ModLoader 核心或原始 ZIP、modList。
  check 不需要 HTML；list、check、extract 不修改 HTML。
  extract 根目錄相對於 HTML 所在目錄，預設 export_時間戳；ZIP 子目錄預設 mod。
  匯出清單使用 ./ 相對路徑，既有根目錄不覆蓋。
  reverse 僅移除清單中的同名內嵌模組，不匯出 ZIP。
""")
    ap.add_argument('--html',type=Path,default=Path('Degrees of Lewdity.html'),metavar='HTML',help='遊戲 HTML 路徑（預設：Degrees of Lewdity.html）')
    sub=ap.add_subparsers(dest='cmd',required=True,title='快速指令',metavar='指令')
    def command(name, summary, detail, examples):
        return sub.add_parser(name,help=summary,description=detail,formatter_class=fmt,
                              epilog='範例：\n'+ '\n'.join('  '+ap.prog+' '+x for x in examples))
    def list_arg(parser):
        parser.add_argument('modlist',type=Path,nargs='?',default=Path('modList.json'),metavar='MODLIST',help='模組清單 JSON 路徑（預設：modList.json）')
    command('list','列出已內嵌模組','顯示內嵌模組名稱、版本、ZIP 大小與總數。不修改 HTML。',['list','--html game.html list'])
    c=command('check','檢查外部模組清單','檢查 ZIP 是否可讀、根目錄 boot.json 是否可解析、模組名稱是否有效及重複。列出詳細紀錄；有錯誤時回傳非零結束碼。不需要 HTML，不執行完整 ZIP CRC 檢查。',['check','check custom.json']); list_arg(c)
    c=command('merge','依清單整合模組','依模組內部名稱新增或替換。一般模式先檢查整份清單，有錯誤即停止；--select 模式可選擇有效項目。\n同名衝突：y 替換、n 略過、a 全替換、s 全略過、q 取消。修改前備份 HTML。',['merge','merge custom.json','merge --select']); list_arg(c)
    c.add_argument('--select',action='store_true',help='開啟互動式多選介面，預設全選有效模組，無效項目不可選')
    c=command('update','更新單一已內嵌模組','以 ZIP 的內部名稱配對既有模組，不新增不存在的模組。允許同版本替換及降版；內容不同時詢問是否替換，修改前備份。',['update mods/example.zip']); c.add_argument('zip',type=Path,metavar='ZIP',help='用於替換的外部模組 ZIP 路徑')
    c=command('remove','依名稱移除單一內嵌模組','依 boot.json 的 name 精確配對，必須唯一符合。確認後移除並備份 HTML。',['remove "Example Mod"']); c.add_argument('name',metavar='NAME',help='模組內部名稱（不是 ZIP 檔名；含空格請加引號）')
    c=command('extract','匯出全部內嵌模組','匯出 ZIP 與 modList.json，不修改 HTML。根目錄相對於 HTML 所在目錄，預設 export_時間戳（重名追加流水號）。手動指定的根目錄不得已存在。ZIP 子目錄預設 mod，可用 . 直接放在根目錄，不可使用絕對路徑或 ..。清單固定放在根目錄，使用 ./ 相對路徑。',['extract','extract exported_mods','extract ../export --subdir mods/core','extract exported_mods --subdir .'])
    c.add_argument('folder',type=Path,nargs='?',metavar='FOLDER',help='匯出根目錄（選填，預設 HTML 同目錄下 export_時間戳）')
    c.add_argument('--subdir',default='mod',metavar='SUBDIR',help='ZIP 存放子目錄（預設 mod；. 表示根目錄）')
    c=command('reverse','依 modList 移除同名內嵌模組','依清單 ZIP 的內部名稱比對，不限制版本。無效 ZIP 略過並記錄；列出符合項目，確認後全部移除。保留清單外模組，自動備份，不匯出 ZIP。若需選擇性移除，請使用 UI。',['reverse','reverse custom.json']); list_arg(c)
    c=command('restore','從備份還原遊戲 HTML','驗證指定備份可讀取後，先備份目前 HTML，再以指定備份完整還原。指令模式不另行詢問確認。',['restore game.html.20261129-143100-000000.bak','--html game.html restore old.bak']); c.add_argument('backup',type=Path,metavar='BACKUP',help='欲還原的 HTML 備份檔路徑（必填）')
    command('help','顯示完整使用說明','閱讀與 UI 共用的完整指南，不需要遊戲 HTML。',['help'])
    argv=sys.argv[1:]
    # 無參數啟動時直接進入主選單。
    if not argv:
        return interactive(Path('Degrees of Lewdity.html').resolve())
    # 保留舊版 HTML 在前的指令格式。
    if argv and argv[0].lower().endswith('.html'):
        argv=['--html',argv[0],*argv[1:]]
    a=ap.parse_args(argv); p=a.html.resolve()
    if a.cmd=='help': print_guide(); return
    if a.cmd=='check': scan(a.modlist); return
    if not p.is_file(): raise ValueError(f'找不到遊戲 HTML：{p}；請使用 --html 指定檔名')
    if a.cmd=='restore':
        raw,_,_=load(a.backup); backup(p); atomic(p,raw); print('已還原'); return
    if a.cmd=='merge' and a.select:
        new=select_mods(a.modlist)
        if new is None: return
    raw,m,mods=load(p)
    if a.cmd=='list': listing(mods); return
    if a.cmd=='merge':
        new=new if a.select else scan(a.modlist,keep=True)
        mods=merge(mods,new)
    elif a.cmd=='update':
        d=a.zip.read_bytes(); info(d,str(a.zip),True); mods=merge(mods,[d],True)
    elif a.cmd=='remove':
        hits=[d for d in mods if info(d)[0]==a.name]
        if len(hits)!=1: raise ValueError('找不到唯一指定模組')
        if input(f'移除 {a.name}？[y/N] ').lower()!='y': return
        mods=[d for d in mods if info(d)[0]!=a.name]
    elif a.cmd=='extract':
        export(mods,default_export_path(p,'export') if a.folder is None else export_root(p,a.folder),a.subdir); return
    elif a.cmd=='reverse':
        ids=reverse_candidates(a.modlist,mods)
        if not ids: print('沒有符合條件的模組，HTML 未修改'); return
        for i in ids:
            n,v=info(mods[i]); print(f'  {n} | {v}')
        if input(f'移除上述 {len(ids)} 個模組，保留其他模組？[y/N] ').lower()!='y': return
        reverse_remove(p,raw,m,mods,ids); return
    save(p,raw,m,mods)
if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e: print('停止：',e); raise SystemExit(1)
