import ctypes as C, errno, fcntl, json, mmap, os, select, signal, socket, struct, time, sys
from pathlib import Path
from sidebar_performance import Menu, session_key
from system_levels import NativeLevels
from quick_typeface import Typeface
from system_tools import Reader
from power_status import Battery
from sidebar_profile import descendant, load_profile
from portmaster_exit import existing_portmaster_exit, force_exit
from scope_control import active_scope, session_display_process, stop_scope
from custom_controls import offer_custom
from port_controls import discover as discover_port_controls
from native_controls import NativeControls, psp_can_open
from keyboard_picker import KEYS as PICKER_KEYS, action_label
import subprocess
from sidebar_process import name_sidebar_process
import stat
import pwd
if sys.argv[1:] == ["--watch"] or sys.argv[-1:] == ["--normal"]:
    name_sidebar_process()
if not __debug__:
    raise SystemExit("Guard assertions must remain enabled")
U=C.c_uint32; Q=C.c_uint64; I=C.c_int; P=C.c_void_p
class Plane(C.Structure):
    _fields_=[("count_formats",U),("formats",C.POINTER(U)),("plane_id",U),("crtc_id",U),("fb_id",U),("crtc_x",U),("crtc_y",U),("x",U),("y",U),("possible_crtcs",U),("gamma_size",U)]
class Props(C.Structure):
    _fields_=[("count_props",U),("props",C.POINTER(U)),("prop_values",C.POINTER(Q))]
class Prop(C.Structure):
    _fields_=[("prop_id",U),("flags",U),("name",C.c_char*32)]
D=C.CDLL("libdrm.so.2",use_errno=True)
def bind(n,ret,*args):
    f=getattr(D,n); f.restype=ret; f.argtypes=args; return f
ismaster=bind("drmIsMaster",I,I)
dropmaster=bind("drmDropMaster",I,I)
cap=bind("drmSetClientCap",I,I,Q,Q)
plane=bind("drmModeGetPlane",C.POINTER(Plane),I,U)
freeplane=bind("drmModeFreePlane",None,C.POINTER(Plane))
props=bind("drmModeObjectGetProperties",C.POINTER(Props),I,U,U)
freeprops=bind("drmModeFreeObjectProperties",None,C.POINTER(Props))
prop=bind("drmModeGetProperty",C.POINTER(Prop),I,U)
freeprop=bind("drmModeFreeProperty",None,C.POINTER(Prop))
addfb=bind("drmModeAddFB2",I,I,U,U,U,C.POINTER(U),C.POINTER(U),C.POINTER(U),C.POINTER(U),U)
rmfb=bind("drmModeRmFB",I,I,U)
alloc=bind("drmModeAtomicAlloc",P)
add=bind("drmModeAtomicAddProperty",I,P,U,U,Q)
commit=bind("drmModeAtomicCommit",I,I,P,U,P)
free=bind("drmModeAtomicFree",None,P)
def io(fd,n,b):
    return fcntl.ioctl(fd,(3<<30)|(len(b)<<16)|(ord("d")<<8)|n,b)
def rows():
    return [x for l in Path("/sys/kernel/debug/dri/0/clients").read_text().splitlines()[1:] if len(x:=l.split())>=7]
def owners(rs): return [(x[0],int(x[1])) for x in rs if x[3]=="y"]
record=Path("/run/rg52-session/session.json")
EXECUTABLES = {"ra":"/opt/retroarch/bin/retroarch", "psp":"/opt/ppsspp/PPSSPPSDL",
               "port":"/roms/ports/powdertoy/powdertoy-kmsdrm", "classi":"/roms/ports/classicube/ClassiCube",
               "ra32":"/opt/retroarch/bin/retroarch32"}

def normal_candidate(session, clients):
    if session_key(session) is None:
        return None
    if type(frontend := session.get("frontend_pid")) is not int or frontend <= 1:
        return None
    masters = [row for row in clients if row[3] == "y"]
    eligible = []
    for row in masters or clients:
        try:
            pid = int(row[1])
            exe = os.readlink(f"/proc/{pid}/exe")
        except (ValueError, OSError):
            continue
        if session_display_process(session, pid, descendant):
            kind = next((name for name, expected in EXECUTABLES.items() if exe == expected), "game")
            if (kind, pid) not in eligible:
                eligible.append((kind, pid))
    return eligible[0] if len(eligible) == 1 else None

if sys.argv[1:] == ["--watch"]:
    if os.geteuid() != 0:
        raise SystemExit("Display worker requires DRM and input privileges")
    while True:
        try:
            candidate = normal_candidate(json.loads(record.read_text()), rows())
            if candidate:
                subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()),
                                candidate[0], str(candidate[1]), "--normal"], check=False)
        except (OSError, ValueError):
            pass
        time.sleep(0.7)
s=json.loads(record.read_text())
before=owners(rows())
kind, child = sys.argv[1], int(sys.argv[2])
normal = len(sys.argv) == 4 and sys.argv[3] == "--normal"
assert len(sys.argv) == (4 if normal else 3)
assert session_key(s) is not None
if normal:
    assert normal_candidate(s, rows()) == (kind, child)
else:
    name = {"psp":"R6D PPSSPP Exit Probe", "port":"R6D Powder Toy Exit Probe", "ra":"R6D RetroArch Exit Probe"}[kind]
    assert s.get("game_identity")==f"ports:/roms/ports/{name}.sh"
    assert os.path.realpath(f"/proc/{child}/exe")==EXECUTABLES[kind]
assert any(int(r[1])==child for r in rows()) and (not before or (len(before)==1 and before[0][1]==child)), "expected game display client"
def cancel(sig,_): raise InterruptedError("interrupted by signal %d"%sig)
for sig in (signal.SIGTERM,signal.SIGHUP,signal.SIGINT): signal.signal(sig,cancel)

device="/dev/input/by-path/platform-play_joystick-event-joystick"
grab_ioctl=(1<<30)|(4<<16)|(ord("E")<<8)|0x90
event=struct.Struct("@llHHi")
control=None; witness=None; grabbed=False
counts={"during_grab": [0,0], "after_release": [0,0]}
def batch(node):
    try: data=os.read(node,event.size*128)
    except BlockingIOError: return []
    if not data: raise OSError("controller disconnected")
    return [(typ,code,value) for _,_,typ,code,value in event.iter_unpack(data)]
def collect(phase,seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if owners(rows())!=before or not valid_session():
            raise RuntimeError("game session/display owner changed")
        for node in select.select([control,witness],[],[],min(0.2,max(0,end-time.monotonic())))[0]:
            for typ,code,val in batch(node):
                if (typ==1 and 544<=code<=547 and val==1) or (typ==3 and code in (16,17) and val!=0):
                    counts[phase][node==witness]+=1
    print(phase, "capture/witness D-pad presses:", counts[phase], flush=True)

def neutral():
    keys=bytearray(96)
    fcntl.ioctl(control,(2<<30)|(len(keys)<<16)|(ord("E")<<8)|0x18,keys,True)
    if any(keys):
        return False
    for axis in (16,17):
        buf=bytearray(24)
        try:
            fcntl.ioctl(control,(2<<30)|(len(buf)<<16)|(ord("E")<<8)|(0x40+axis),buf,True)
        except OSError as e:
            if e.errno==errno.EINVAL: continue
            raise
        if struct.unpack_from("=i",buf)[0]!=0: return False
    return True
def arm():
    down=None
    qualified=False
    deadline=time.monotonic()+(86400 if normal else 45)
    print("ARMED: hold Home and release to open",flush=True)
    while time.monotonic()<deadline:
        if owners(rows())!=before or json.loads(record.read_text())["session_id"]!=s["session_id"]:
            raise RuntimeError("game session/display owner changed")
        for node in select.select([control,witness],[],[],0.10)[0]:
            for typ,code,value in batch(node):
                if node==control and typ==1 and code==316:
                    if value==1:
                        down=time.monotonic()
                        qualified=False
                    elif value==0:
                        qualified=down is not None and time.monotonic()-down>=0.78
                        down=None
        if qualified and neutral():
            time.sleep(0.15)
            if neutral():
                print("Home release and neutral input confirmed before grab",flush=True)
                return True
    return False
def valid_session():
    current = json.loads(record.read_text())
    return (session_key(current) == session_key(s)
            and (not normal or normal_candidate(current, rows()) == (kind, child)))
profile = load_profile(s, record, valid_session) if normal else None
exit_socket = (record.parent / ("exit-" + s["session_id"] + ".sock") if normal
               else Path(__file__).resolve().parent / kind / "command.sock")
def native_exit_available():
    if not normal:
        return True
    try:
        info = exit_socket.lstat()
        return stat.S_ISSOCK(info.st_mode) and info.st_uid == pwd.getpwnam("ark").pw_uid and not info.st_mode & 0o077
    except (OSError, KeyError):
        return False
def menu_for_current_game():
    native = native_exit_available()
    portmaster = existing_portmaster_exit(s, child) if normal and not native else None
    scope = active_scope(s, child) if normal else None
    preferred_exit = native or portmaster is not None
    controls = None
    if normal and scope:
        controls = discover_port_controls(s, child, valid_session)
        if controls is None:
            controls = offer_custom(s, child, valid_session)
    native_controls = None
    if normal and native and (kind in ("ra", "ra32") or (kind == "psp" and psp_can_open(s))):
        native_controls = NativeControls(kind if kind == "psp" else "ra")
    menu = Menu.open(profile.backend if profile else None,
                     profile.read if profile else None,
                     profile.save if profile else None,
                     preferred_exit or scope is not None, common=normal,
                     force=portmaster is not None or (scope is not None and not preferred_exit),
                     extra_force=scope is not None and preferred_exit, controls=controls,
                     native_controls=native_controls, system_levels=NativeLevels(),
                     diagnostics=Reader().snapshot, battery=Battery().snapshot)
    return menu, portmaster, scope, preferred_exit

fd=os.open("/dev/dri/card0",os.O_RDWR|os.O_CLOEXEC)
PANEL_W,PANEL_H=288,720
W,H=PANEL_H,PANEL_W
PICKER_H=1280

def current_picker():
    return menu.panel.picker if menu.page == "controls" and menu.panel is not None else None

try:
    typeface = Typeface()
except (OSError, AttributeError):
    typeface = None

def panel_pixels(picker=None):
    logical_width = PICKER_H if picker else PANEL_W
    pixels=bytearray(struct.pack("<I",0x142235)*(W*logical_width))
    glyphs={"X":"10001 10001 01010 00100 01010 10001 10001","A":"01110 10001 10001 11111 10001 10001 10001","B":"11110 10001 10001 11110 10001 10001 11110","C":"01111 10000 10000 10000 10000 10000 01111","E":"11111 10000 10000 11110 10000 10000 11111","G":"01111 10000 10000 10111 10001 10001 01111","I":"11111 00100 00100 00100 00100 00100 11111","K":"10001 10010 10100 11000 10100 10010 10001","L":"10000 10000 10000 10000 10000 10000 11111","M":"10001 11011 10101 10101 10001 10001 10001","N":"10001 11001 10101 10011 10001 10001 10001","O":"01110 10001 10001 10001 10001 10001 01110","Q":"01110 10001 10001 10001 10101 10010 01101","R":"11110 10001 10001 11110 10100 10010 10001","S":"01111 10000 10000 01110 00001 00001 11110","T":"11111 00100 00100 00100 00100 00100 00100","U":"10001 10001 10001 10001 10001 10001 01110","D":"11110 10001 10001 10001 10001 10001 11110","H":"10001 10001 10001 11111 10001 10001 10001","F":"11111 10000 10000 11110 10000 10000 10000","P":"11110 10001 10001 11110 10000 10000 10000","V":"10001 10001 10001 10001 10001 01010 00100","W":"10001 10001 10001 10101 10101 11011 10001"}
    glyphs["%"]="11001 11010 00100 01000 10110 00110 00000"
    glyphs["-"]="00000 00000 00000 11111 00000 00000 00000"
    glyphs.update({"1":"00100 01100 00100 00100 00100 00100 01110","2":"01110 10001 00001 00010 00100 01000 11111","J":"00111 00010 00010 00010 10010 10010 01100","Y":"10001 10001 01010 00100 00100 00100 00100"})
    glyphs.update({
        "0":"01110 10001 10011 10101 11001 10001 01110",
        "3":"11110 00001 00001 01110 00001 00001 11110",
        "4":"00110 01010 10010 11111 00010 00010 00010",
        "5":"11111 10000 10000 11110 00001 00001 11110",
        "6":"01110 10000 10000 11110 10001 10001 01110",
        "7":"11111 00001 00010 00100 01000 01000 01000",
        "8":"01110 10001 10001 01110 10001 10001 01110",
        "9":"01110 10001 10001 01111 00001 00001 01110",
        "Z":"11111 00001 00010 00100 01000 10000 11111",
        "[":"01110 01000 01000 01000 01000 01000 01110",
        "]":"01110 00010 00010 00010 00010 00010 01110",
        "\\":"10000 10000 01000 00100 00010 00001 00001",
        "/":"00001 00001 00010 00100 01000 10000 10000",
        "`":"01000 00100 00000 00000 00000 00000 00000",
        "'":"00100 00100 01000 00000 00000 00000 00000",
        ";":"00000 00100 00100 00000 00100 00100 01000",
        ",":"00000 00000 00000 00000 00100 00100 01000",
        ".":"00000 00000 00000 00000 00000 00100 00100",
        "=":"00000 00000 11111 00000 11111 00000 00000",
        "+":"00000 00100 00100 11111 00100 00100 00000",
        "*":"00000 10101 01110 11111 01110 10101 00000",
    })
    def rect(x,y,w,h,color):
        if x < 0 or y < 0 or x+w > logical_width or y+h > PANEL_H:
            return
        xx,yy=PANEL_H-y-h,x
        line=struct.pack("<I",color)*h
        for i in range(w):
            at=((yy+i)*W+xx)*4
            pixels[at:at+len(line)]=line
    sizes = {1: 12, 2: 18, 3: 25, 4: 32, 6: 46}
    def ink_for(label,size):
        return typeface.ink(label,sizes[size]) if typeface is not None else None
    def measure(label,size):
        ink = ink_for(label,size)
        return ink[0] if ink is not None else len(label)*6*size
    def text(atx,aty,label,size,color):
        ink = ink_for(label,size)
        if ink is not None:
            typeface.draw(pixels,PANEL_H,logical_width,atx,aty,ink,color)
            return
        for i,ch in enumerate(label):
            if ch==" ": continue
            for row,line in enumerate(glyphs.get(ch, glyphs["-"]).split()):
                for col,bit in enumerate(line):
                    if bit=="1": rect(atx+(i*6+col)*size,aty+row*size,size,size,color)
    if picker:
        rect(0,0,logical_width,8,0x66c0ff)
        text(32,29,"ASSIGN " + menu.panel.rows()[menu.panel.index],4,0xffffff)
        text(32,75,"KEYBOARD",2,0xa9c8de)
        rect(19,495,1242,123,0x1c3044)
        text(32,513,"MOUSE",2,0xa9c8de)
        for i,k in enumerate(PICKER_KEYS):
            enabled = k.token in picker.available
            selected = i == picker.index
            color = 0x4184ac if selected else 0x304860 if enabled else 0x1a2938
            rect(k.x,k.y,k.w,k.h,color)
            glyph_size = 2 if measure(k.caption,2) <= k.w-6 else 1
            caption_width = measure(k.caption,glyph_size)
            text(k.x+(k.w-caption_width)//2,k.y+(k.h-7*glyph_size)//2,k.caption,glyph_size,
                 0xffffff if enabled else 0x718394)
        text(32,638,action_label(picker.value),3,0xffffff)
        text(32,684,"LEFT STICK MOVE   A ASSIGN   B CANCEL",2,0xa9c8de)
        return pixels
    rect(0,0,PANEL_W,6,0x66c0ff)
    if menu.page == "power":
        values = menu.battery.values
        def centered(y, message, scale, color, center_x=PANEL_W//2):
            text(center_x - measure(message,scale)//2, y, message, scale, color)
        text(20,32,"POWER",3,0xffffff)
        rect(34,88,206,94,0xa9c8de)
        rect(240,114,14,42,0xa9c8de)
        rect(39,93,196,84,0x1c3044)
        percent = values.get("percent")
        if percent is not None:
            rect(39,93,(196*int(percent))//100,84,0x275777)
        centered(114, percent+"%" if percent is not None else "--", 6, 0xffffff, center_x=137)
        status = values.get("status", "BATTERY UNAVAILABLE")
        if status == "PLUGGED IN, NOT CHARGING":
            centered(202,"PLUGGED IN",2,0xa9c8de)
            centered(224,"NOT CHARGING",2,0xa9c8de)
        else:
            centered(203,status,2,0xa9c8de)
        line = 257
        for key, label in (("temp","BATTERY TEMP"), ("external","AC/USB"), ("draw","BATTERY DRAW"),
                           ("charge","CHARGE RATE"), ("voltage","VOLTAGE")):
            if key != "temp" and key not in values:
                continue
            value = values.get(key, "--").upper()
            text(20,line,label,2,0xffffff)
            text(269-measure(value,2),line,value,2,0xa9c8de)
            line += 28
        rect(17,line+14,254,47,0x275777)
        text(28,line+30,"BACK",2,0xffffff)
        text(22,line+77,"A SELECT   B BACK",2,0xa9c8de)
        return pixels
    text(20,32,{"main":"QUICK MENU","performance":"PERFORMANCE","confirm":"EXIT TO LIBRARY","controls":"CONTROLS","native_controls":"CONTROLS", "system_tools":"SYSTEM TOOLS"}[menu.page],3,0xffffff)
    if menu.hint():
        words = menu.hint().split()
        line = ""
        ypos = 68
        for word in words:
            if len(line) + len(word) > 20:
                text(20,ypos,line,2,0xa9c8de)
                ypos += 15
                line = ""
            line = (line + " " + word).strip()
        text(20,ypos,line,2,0xa9c8de)
    sliders = menu.sliders_by_row()
    for index,label in enumerate(menu.rows()):
        top=102+index*55
        rect(17,top,254,48,0x275777 if index==menu.index else 0x1c3044)
        value=menu.values_by_row().get(index)
        if index in sliders:
            level = sliders[index]
            text(28,top+6,label,2,0xffffff)
            if level is None:
                text(28,top+29,"UNAVAILABLE",2,0xa9c8de)
            else:
                rect(28,top+32,157,6,0x52667a)
                rect(28,top+32,(157*level)//100,6,0x66c0f4)
                value_text = str(level) + "%"
                text(257-measure(value_text,2),top+27,value_text,2,0xffffff)
        elif value and menu.page in ("controls", "system_tools"):
            text(28,top+7,label,2,0xffffff)
            text(28,top+28,value,2,0xa9c8de)
        else:
            text(28,top+15,label,2,0xffffff)
            if value:
                text(260-measure(value,2),top+15,value,2,0xa9c8de)
    footer = max(410,118+55*len(menu.rows()))
    text(22,footer,"A SELECT   B BACK",2,0xa9c8de)
    if sliders:
        text(22,footer+23,"LEFT RIGHT ADJUST",2,0xa9c8de)
    return pixels

handle=0; fb=U(); req=None; active=False; exit_requested=False
picker_handle=0; picker_fb=U(); picker_req=None; picker_live=False; picker_disabled=False
try:
    if not before and ismaster(fd)==1: assert dropmaster(fd)==0
    rs=rows()
    assert owners(rs)==before and [x[3] for x in rs if int(x[1])==os.getpid()]==["n"], "not a proven non-master"
    assert cap(fd,3,1)==0, "atomic unavailable"
    def getplane(i):
        ptr=plane(fd,i)
        assert ptr, ("plane unavailable",i)
        try: return ptr.contents.crtc_id,ptr.contents.fb_id
        finally: freeplane(ptr)
    crtc,primary_fb=getplane(57)
    assert crtc and primary_fb and getplane(79)==(0,0), "expected active primary and unused plane 79"
    pp=props(fd,79,0xeeeeeeee)
    assert pp, "could not enumerate plane properties"
    ids={}
    try:
        for i in range(pp.contents.count_props):
            num=pp.contents.props[i]
            p=prop(fd,num)
            if p:
                try: ids[p.contents.name.decode()]=num
                finally: freeprop(p)
    finally: freeprops(pp)
    raw=io(fd,0xb2,struct.pack("=6IQ",H,W,32,0,0,0,0))
    _,_,_,_,handle,pitch,size=struct.unpack("=6IQ",raw)
    _,_,offset=struct.unpack("=IIQ",io(fd,0xb3,struct.pack("=IIQ",handle,0,0)))
    def draw(dst_size, dst_offset, dst_pitch, height, picker=None):
        with mmap.mmap(fd,dst_size,flags=mmap.MAP_SHARED,prot=mmap.PROT_READ|mmap.PROT_WRITE,offset=dst_offset) as surface:
            px=panel_pixels(picker)
            for y in range(height):
                surface[y*dst_pitch:y*dst_pitch+4*W]=px[y*4*W:(y+1)*4*W]
    def render():
        draw(size, offset, pitch, H)

    def setup_picker():
        global picker_handle, picker_req, picker_buffer
        if not any("720x1280" in p.read_text().splitlines()
                   for p in Path("/sys/class/drm").glob("card0-*/modes")):
            raise ValueError("Unqualified display size")
        raw=io(fd,0xb2,struct.pack("=6IQ",PICKER_H,W,32,0,0,0,0))
        _,_,_,_,picker_handle,pitch2,size2=struct.unpack("=6IQ",raw)
        _,_,offset2=struct.unpack("=IIQ",io(fd,0xb3,struct.pack("=IIQ",picker_handle,0,0)))
        if addfb(fd,W,PICKER_H,fourcc,(U*4)(picker_handle),(U*4)(pitch2),(U*4)(),C.byref(picker_fb),0):
            raise OSError("Picker framebuffer unavailable")
        picker_buffer=(size2, offset2, pitch2)
        picker_req=alloc()
        if not picker_req:
            raise OSError("Picker atomic request unavailable")
        for name,value in {"FB_ID":picker_fb.value,"CRTC_ID":crtc,"CRTC_X":0,"CRTC_Y":0,
                           "CRTC_W":W,"CRTC_H":PICKER_H,"SRC_X":0,"SRC_Y":0,
                           "SRC_W":W<<16,"SRC_H":PICKER_H<<16}.items():
            if add(picker_req,79,ids[name],value)<0:
                raise OSError("Picker plane geometry rejected")

    def present():
        global picker_live, picker_disabled
        picker = current_picker()
        if picker is not None and not picker_live:
            try:
                if picker_disabled:
                    raise ValueError("Picker not available for this display")
                if not picker_req:
                    setup_picker()
                draw(*picker_buffer, PICKER_H, picker)
                if not valid_session() or owners(rows())!=before or getplane(79)!=(crtc,fb.value):
                    raise RuntimeError("Session or display changed before keyboard")
                if commit(fd,picker_req,0x100,None) or commit(fd,picker_req,0,None):
                    raise OSError("Full-screen picker not accepted")
            except (OSError, ValueError) as error:
                print("KEYBOARD UNAVAILABLE:",str(error),flush=True)
                picker_disabled=True
                menu.panel.cancel_picker("KEYBOARD UNAVAILABLE")
                render()
                return
            picker_live=True
            assert getplane(79)==(crtc,picker_fb.value), "wrong keyboard framebuffer"
            print("KEYBOARD PICKER OPEN",flush=True)
        elif picker is not None:
            draw(*picker_buffer, PICKER_H, picker)
        else:
            render()
            if picker_live:
                assert valid_session() and owners(rows())==before and getplane(79)==(crtc,picker_fb.value)
                assert commit(fd,req,0,None)==0 and getplane(79)==(crtc,fb.value), "could not return to sidebar"
                picker_live=False
                print("KEYBOARD PICKER CLOSED",flush=True)
    fourcc=int.from_bytes(b"XR24","little")
    result=addfb(fd,W,H,fourcc,(U*4)(handle),(U*4)(pitch),(U*4)(),C.byref(fb),0)
    assert result==0, ("framebuffer allocation failed",result,C.get_errno())
    req=alloc()
    assert req
    for name,value in {"FB_ID":fb.value,"CRTC_ID":crtc,"CRTC_X":0,"CRTC_Y":0,"CRTC_W":W,"CRTC_H":H,"SRC_X":0,"SRC_Y":0,"SRC_W":W<<16,"SRC_H":H<<16}.items():
        assert name in ids and add(req,79,ids[name],value)>=0, name
    assert owners(rows())==before and getplane(79)==(0,0), "display changed before dry run"
    C.set_errno(0)
    rc=commit(fd,req,0x100,None)
    err=C.get_errno()
    print("Non-master plane 79 framebuffer attach, TEST_ONLY:",rc,errno.errorcode.get(err,err),flush=True)
    assert rc==0, "dry run rejected; no drawing attempted"
    assert getplane(57)[0]==crtc and getplane(57)[1] and getplane(79)==(0,0) and owners(rows())==before and valid_session(), "game display or session changed"
    control=os.open(device,os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
    witness=os.open(device,os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
    if not arm(): raise SystemExit("No Home hold detected; nothing was drawn or grabbed")
    batch(witness)
    # The game may finish setting up its exit socket or helper long after
    # taking the display. Resolve exit routes on Home, not during startup.
    assert valid_session(), "game session changed while armed"
    menu, portmaster_target, custom_scope, native_or_portmaster = menu_for_current_game()
    render()
    assert valid_session() and owners(rows())==before and getplane(79)==(0,0), "display changed while armed"
    fcntl.ioctl(control,grab_ioctl,1)
    grabbed=True
    C.set_errno(0)
    rc=commit(fd,req,0,None)
    assert rc==0, ("live attach rejected",rc,C.get_errno())
    active=True
    print("LIVE: plane 79:",getplane(79),"; primary:",getplane(57),"; master:",owners(rows()),flush=True)
    assert getplane(79)==(crtc,fb.value), "display did not report the probe framebuffer"
    end=time.monotonic()+(120 if normal else 35)
    down=set(); dismissed=False; witness_b=0; reason="timeout"
    stick=[0,0]
    stick_dir=None
    repeat_at=0.0
    def picker_direction():
        x,y=stick
        if max(abs(x),abs(y)) < 14500:
            return None
        if abs(x)>=abs(y):
            return "right" if x>0 else "left"
        return "down" if y>0 else "up"
    while time.monotonic()<end and not dismissed:
        if owners(rows())!=before or not valid_session():
            raise RuntimeError("game session/display owner changed")
        for node in select.select([control,witness],[],[],0.07 if current_picker() else 0.2)[0]:
            for typ,code,value in batch(node):
                if node==witness:
                    if typ==1 and code in (304,305,544,545): witness_b+=1
                    continue
                if typ==1 and value in (0,1) and (288<=code<=319 or 544<=code<=547):
                    print("controller key",code,value,flush=True)
                action=None
                if typ==1 and value==1:
                    action={544:"up",545:"down",546:"left",547:"right"}.get(code)
                if typ==3 and code in (0,1) and current_picker():
                    stick[code]=value
                    direction=picker_direction()
                    if direction != stick_dir:
                        stick_dir=direction
                        repeat_at=time.monotonic()+0.30
                        action=direction
                elif typ==3 and ((code in (16,17) and value) or (code==1 and abs(value)>15000)):
                    action=("right" if value>0 else "left") if code==16 else ("down" if value>0 else "up")
                if typ==1 and code in (304,305):
                    if value==1: down.add(code)
                    elif value==0 and code in down:
                        down.remove(code)
                        action="accept" if code==304 else "back"
                if action:
                    result=menu.handle(action)
                    if result:
                        exit_requested=result in ("exit", "force_exit")
                        reason=result
                        dismissed=True
                        break
                    present()
                    if not current_picker():
                        stick[:]=[0,0]
                        stick_dir=None
            if dismissed: break
        if not dismissed and menu.tick():
            present()
        if not dismissed and current_picker() and stick_dir and time.monotonic()>=repeat_at:
            menu.handle(stick_dir)
            repeat_at=time.monotonic()+0.13
            present()
    print("Dismissal:",reason,"; face/D-pad events on witness:",witness_b,flush=True)
    deadline=time.monotonic()+2
    while not neutral() and time.monotonic()<deadline:
        time.sleep(0.05)
    print("Neutral before release:",neutral(),flush=True)
finally:
    try:
        if active and getplane(79)[1] in (fb.value, picker_fb.value) and getplane(79)[1]!=0:
            off=alloc()
            if off:
                try:
                    if add(off,79,ids["FB_ID"],0)>=0 and add(off,79,ids["CRTC_ID"],0)>=0:
                        print("Detach status:",commit(fd,off,0,None),flush=True)
                finally: free(off)
    finally:
        if req: free(req)
        if picker_req: free(picker_req)
        if picker_fb.value: rmfb(fd,picker_fb)
        if picker_handle: io(fd,0xb4,struct.pack("=I",picker_handle))
        if fb.value: print("Release test framebuffer:",rmfb(fd,fb),flush=True)
        if handle: io(fd,0xb4,struct.pack("=I",handle))
        try:
            print("After cleanup: primary",getplane(57),"; plane 79",getplane(79),"; master",owners(rows()),flush=True)
            if active: assert getplane(79)==(0,0) and getplane(57)[0]==crtc and owners(rows())==before, "cleanup verification did not match expected state"
        finally:
            os.close(fd)
            if grabbed:
                try: fcntl.ioctl(control,grab_ioctl,0)
                finally: grabbed=False

print("CONTROLS RELEASED",flush=True)
try:
    if reason == "native_controls":
        if neutral() and valid_session() and native_exit_available():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(4)
                    client.connect(str(exit_socket))
                    client.sendall(("CONTROLS " + s["session_id"] + "\n").encode())
                    print("NATIVE CONTROLS:", client.recv(160).decode(errors="replace").strip(), flush=True)
            except OSError:
                print("NATIVE CONTROLS: UNAVAILABLE", flush=True)
    elif reason == "controls_apply":
        try:
            if not neutral() or not valid_session():
                raise ValueError("Game changed before applying controls")
            menu.controls.save(menu.panel.values)
            print("CONTROLS PROFILE SAVED", flush=True)
        except (OSError, ValueError):
            print("CONTROLS SAVE REFUSED", flush=True)
    elif (exit_requested and custom_scope is not None and neutral() and valid_session()
            and (reason == "force_exit" or not native_or_portmaster)):
        try:
            requested = stop_scope(s, child, custom_scope, valid_session)
        except (OSError, subprocess.SubprocessError):
            requested = False
        print("CUSTOM SCOPE EXIT:", "STOPPED" if requested else "REFUSED", flush=True)
    elif exit_requested and neutral() and valid_session() and native_exit_available():
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
            client.settimeout(7)
            client.connect(str(exit_socket))
            client.sendall(("EXIT "+s["session_id"]+"\n").encode())
            print("NATIVE EXIT RESULT:",client.recv(160).decode(errors="replace").strip(),flush=True)
    elif (exit_requested and portmaster_target is not None and neutral() and valid_session()):
        requested = force_exit(s, child, portmaster_target, valid_session)
        print("PORTMASTER EXIT:", "REQUESTED" if requested else "REFUSED", flush=True)
    elif not normal and active and control is not None and witness is not None:
        collect("after_release",8)
finally:
    if witness is not None: os.close(witness)
    if control is not None: os.close(control)

