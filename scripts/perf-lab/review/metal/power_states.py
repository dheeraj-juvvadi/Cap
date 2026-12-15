"""One read before and one after each process. GPU group only, no system settings changes."""
import ctypes as c

cf=c.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
report=c.CDLL('/usr/lib/libIOReport.dylib')
ptr=c.c_void_p
integer=c.c_long
u64=c.c_uint64
code=c.c_uint32
utf8=0x08000100

def api(lib,name,result,*args):
    f=getattr(lib,name)
    f.restype=result
    f.argtypes=args
    return f

make_string=api(cf,'CFStringCreateWithCString',ptr,ptr,c.c_char_p,code)
get_string=api(cf,'CFStringGetCString',c.c_bool,ptr,c.c_char_p,integer,code)
dict_at=api(cf,'CFDictionaryGetValue',ptr,ptr,ptr)
count=api(cf,'CFArrayGetCount',integer,ptr)
at=api(cf,'CFArrayGetValueAtIndex',ptr,ptr,integer)
release=api(cf,'CFRelease',None,ptr)
channels=api(report,'IOReportCopyChannelsInGroup',ptr,ptr,ptr,u64,u64,u64)
subscribe=api(report,'IOReportCreateSubscription',ptr,ptr,ptr,c.POINTER(ptr),u64,ptr)
snapshot=api(report,'IOReportCreateSamples',ptr,ptr,ptr,ptr)
name=api(report,'IOReportChannelGetChannelName',ptr,ptr)
states=api(report,'IOReportStateGetCount',c.c_int,ptr)
state_name=api(report,'IOReportStateGetNameForIndex',ptr,ptr,c.c_int)
residency=api(report,'IOReportStateGetResidency',c.c_int64,ptr,c.c_int)

def cfs(s): return make_string(None,s.encode('utf8'),utf8)
def pystr(s):
    buf=c.create_string_buffer(512)
    if s and get_string(s,buf,len(buf),utf8):
        return buf.value.decode('utf8')

class Gpu:
    def __init__(self):
        group,subgroup=cfs('GPU Stats'),cfs('GPU Performance States')
        self.key=cfs('IOReportChannels')
        self.channels=channels(group,subgroup,0,0,0)
        release(group)
        release(subgroup)
        if not self.channels: raise RuntimeError("No GPU state channel")
        self.effective=ptr()
        self.sub=subscribe(None,self.channels,c.byref(self.effective),0,None)
        if not self.sub: raise RuntimeError("No GPU state subscription")
    def sample(self):
        sample=snapshot(self.sub,self.channels,None)
        if not sample: raise RuntimeError("No GPU state sample")
        array=dict_at(sample,self.key)
        result={}
        if array:
            for i in range(count(array)):
                row=at(array,i)
                group=pystr(name(row)) or str(i)
                for idx in range(states(row)):
                    label=pystr(state_name(row,idx)) or str(idx)
                    result[f"{group}/{label}"]=int(residency(row,idx))
        release(sample)
        if not result: raise RuntimeError("Empty GPU state sample")
        return result

if __name__=="__main__":
    gpu=Gpu()
    print(gpu.sample())
