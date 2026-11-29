#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Copyright (C) 2026 yzddMr6
"""Run the exported ARM64 transport and 3D client with fake IOKit and a simulated used ring.

Usage: gpu-slots.py <exported DroidVMVirtioGpu directory> <test build directory> <ABI header directory>
Requires aarch64-linux-gnu-g++ and qemu-aarch64. No guest or GPU is used.
"""
from pathlib import Path
import subprocess
import sys

source, build, abi = (Path(p).resolve() for p in sys.argv[1:])
build.mkdir(parents=True, exist_ok=True)
stubs = r'''
#pragma once
#include <cassert>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
using IOReturn = uint32_t;
using vm_offset_t = uintptr_t;
using vm_size_t = size_t;
using DTEntry = void *;
constexpr IOReturn kIOReturnSuccess=0, kIOReturnNotReady=1, kIOReturnBadArgument=2,
    kIOReturnNotResponding=3, kIOReturnNoResources=4, kIOReturnIOError=5, kIOReturnTimeout=6;
constexpr int THREAD_UNINT=0, THREAD_TIMED_OUT=1, kSuccess=0;
constexpr uint64_t NSEC_PER_USEC=1000;
static uint64_t clockNs;
static std::string lastLog;
static void (*onSleep)();
static void *wakeEvent;
struct Stalled {};
struct IOLock { bool held=false; };
inline IOLock *IOLockAlloc() { return new IOLock; }
inline void IOLockFree(IOLock *l) { assert(!l->held); delete l; }
inline bool IOLockTryLock(IOLock *l) { if(l->held) return false; l->held=true; return true; }
inline void IOLockLock(IOLock *l) { assert(!l->held); l->held=true; }
inline void IOLockUnlock(IOLock *l) { assert(l->held); l->held=false; }
inline void IOLockWakeup(IOLock *l, void *event, bool) { assert(l->held); wakeEvent=event; }
inline int IOLockSleepDeadline(IOLock *l, void *event, uint64_t deadline, int) {
    assert(onSleep && clockNs < deadline);
    IOLockUnlock(l);
    wakeEvent=nullptr; onSleep();
    assert(wakeEvent==event); IOLockLock(l); return 0;
}
inline uint64_t mach_absolute_time() { return clockNs; }
inline void absolutetime_to_nanoseconds(uint64_t t, uint64_t *out) { *out=t; }
inline void nanoseconds_to_absolutetime(uint64_t t, uint64_t *out) { *out=t; }
inline void IODelay(unsigned) {}
inline uint64_t ml_static_vtop(uintptr_t p) { return p; }
inline int SecureDTLookupEntry(void *, const char *, DTEntry *) { return 1; }
inline int SecureDTGetProperty(DTEntry, const char *, const void **, unsigned *) { return 1; }
inline void IOLog(const char *fmt, ...) {
    char s[512]; va_list a; va_start(a,fmt); vsnprintf(s,sizeof s,fmt,a); va_end(a); lastLog=s;
}
struct OSObject {};
using task_t=void *;
using thread_t=void *;
using wait_result_t=int;
using IOOptionBits=uint64_t;
using IODirection=unsigned;
using IOByteCount=uint64_t;
using addr64_t=uint64_t;
constexpr unsigned kIODirectionInOut=1, kIODirectionOut=2, kIOMapCopybackCache=4, kIOMapAnywhere=8,
    kIOMemoryPhysicallyContiguous=16, kIOMemoryPageable=32, kIOMemoryPurgeable=64, kIOMemoryMapperNone=128,
    kIOMemoryPersistent=256, kIOMemoryLedgerTagGraphics=0, kIOMemoryLedgerFlagNoFootprint=0;
constexpr IOReturn kIOReturnUnsupported=7, kIOReturnExclusiveAccess=8, kIOReturnNoMemory=9,
    kIOReturnVMError=10, kIOReturnBusy=11;
constexpr int KERN_SUCCESS=0;
static task_t kernel_task=reinterpret_cast<void *>(1);
#define IONew(type, count) new type[count]
#define IONewZero(type, count) new type[count]()
#define IODelete(ptr, type, count) do { delete[] (ptr); (ptr)=nullptr; } while(0)
#define IONewData IONew
#define IODeleteData IODelete
inline void IOSleep(unsigned ms) { clockNs+=uint64_t(ms)*1000000; }
inline bool PE_parse_boot_argn(const char *, void *, unsigned) { return false; }
inline bool OSCompareAndSwapPtr(void *before, void *after, void *volatile *at) {
    if(*at!=before) return false; *at=after; return true;
}
inline int kernel_thread_start(void (*)(void *, int), void *, thread_t *) { return 1; }
inline void thread_deallocate(thread_t) {}
inline void IOLockSleep(IOLock *, void *, int) { assert(false); }
extern "C" void proc_selfname(char *name, int size) { snprintf(name,size,"test"); }
struct IOMemoryMap {
    uint64_t getVirtualAddress() { return 0; }
    uint64_t getAddress() { return 0; }
    uint64_t getLength() { return 0; }
    void release() {}
};
struct IOMemoryDescriptor {
    static IOMemoryDescriptor *withPhysicalAddress(uint64_t, uint64_t, unsigned) { return nullptr; }
    static IOMemoryDescriptor *withAddressRange(uint64_t, uint64_t, IOOptionBits, task_t) { return nullptr; }
    IOMemoryMap *map(unsigned) { return nullptr; }
    IOMemoryMap *createMappingInTask(task_t, uint64_t, IOOptionBits) { return nullptr; }
    uint64_t getPhysicalSegment(uint64_t, IOByteCount *, unsigned) { return 0; }
    IOReturn prepare() { return 0; }
    void complete() {}
    void release() {}
};
struct IOBufferMemoryDescriptor : IOMemoryDescriptor {
    static IOBufferMemoryDescriptor *inTaskWithOptions(task_t, IOOptionBits, uint64_t, uint64_t) { return nullptr; }
    static IOBufferMemoryDescriptor *inTaskWithPhysicalMask(task_t, IOOptionBits, uint64_t, uint64_t) { return nullptr; }
    IOReturn setOwnership(task_t, unsigned, unsigned) { return 0; }
    void *getBytesNoCopy() { return nullptr; }
};
struct IOMultiMemoryDescriptor : IOMemoryDescriptor {
    static IOMemoryDescriptor *withDescriptors(IOMemoryDescriptor **, unsigned, unsigned, bool) { return nullptr; }
};
struct IOWorkLoop : OSObject {
    static IOWorkLoop *workLoop() { return nullptr; }
    IOReturn addEventSource(void *) { return 0; }
};
struct IOInterruptEventSource {
    static IOInterruptEventSource *interruptEventSource(OSObject *, void (*)(OSObject *, IOInterruptEventSource *, int)) {
        return nullptr;
    }
    void enable() {}
    void interruptOccurred(void *, void *, int) {}
};
'''
for name in ("IOKit/IOLib.h", "IOKit/IOMemoryDescriptor.h", "IOKit/IOInterruptEventSource.h",
             "IOKit/IOWorkLoop.h", "kern/clock.h", "machine/machine_routines.h", "pexpert/device_tree.h",
             "IOKit/IOBufferMemoryDescriptor.h", "IOKit/IOMultiMemoryDescriptor.h", "pexpert/pexpert.h", "kern/thread.h"):
    p = build / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('#include "stubs.h"\n')
(build / "stubs.h").write_text(stubs)
test = r'''
#include "DroidVMVirtioGpu.cpp"
#include "DroidVMVirtioGpu3D.cpp"
using namespace DroidVMVirtioGpu;
static uint32_t regs[256];
static uint16_t hostUsed;
static uint8_t payload[SlotRequest];
static Client *owner;
static uint32_t tickets[LargeSlots];
static bool returned;
static void setup() {
    registers=reinterpret_cast<uintptr_t>(regs); lock=IOLockAlloc();
    droidvm_virtio_gpu_state=2; hugeOwner=Slots;
    for (unsigned i=0;i<Slots;++i) {
        Slot &s=slots[i];
        s.request=i>=Large ? largeRequest[i-Large] : requests[i];
        s.response=i>=Large ? largeResponse[i-Large] : responses[i];
        s.requestPA=reinterpret_cast<uintptr_t>(s.request); s.responsePA=reinterpret_cast<uintptr_t>(s.response);
    }
}
static void host_return(uint32_t ticket) {
    Slot &s=slots[ticket&255];
    Header response=*reinterpret_cast<Header *>(s.request); response.type=0x1100;
    memcpy(s.response,&response,sizeof response);
    auto used=reinterpret_cast<Used *>(queues[0]+UsedOffset+4);
    used[hostUsed%QueueSize]={(ticket&255)*2,sizeof response};
    *reinterpret_cast<uint16_t *>(queues[0]+UsedOffset+2)=++hostUsed;
}
static void return_large_commands() {
    for (uint32_t ticket:tickets) host_return(ticket);
    completionEpoch();  // receive responses, leaving Done slots for their client to collect
    returned=true;
}
static void measured_stall() {
    assert(owner->pendingCount==12 && droidvm_virtio_gpu_in_flight==0);
    for (unsigned i=0;i<Large;++i) assert(slots[i].state==Free);
    for (unsigned i=Large;i<Slots;++i) assert(slots[i].state==Done && slots[i].type==0x207);
}
static void host_progress_while_waiting() {
    clockNs+=1000000000;
    if (!returned) return_large_commands();
    // Small synchronous commands keep returning, as in the measured stall. They renew
    // the existing 60-second no-response deadline but do not collect the client's fences.
    Header h={0x100,0,0,0,0,{}}; uint32_t ticket; IOReturn result;
    assert(post(&h,sizeof h,nullptr,0,sizeof h,false,&ticket)==0);
    host_return(ticket); completionEpoch();
    assert(poll(ticket,&result) && result==0);
    measured_stall();
    if (clockNs>=225000000000ULL) throw Stalled{};
}
static Client *make_client(uintptr_t connection, const char *name) {
    Client *c=client(reinterpret_cast<void *>(connection),true);
    assert(c); c->context=15+connection; c->rings=1;
    snprintf(c->name,sizeof c->name,"%s",name);
    return c;
}
static uint64_t client_submit(Client *c) {
    droidvm_virtgpu_execbuffer in={}; in.flags=DROIDVM_VIRTGPU_EXEC_FENCE;
    in.size=sizeof payload;
    droidvm_virtgpu_execbuffer_reply out={};
    IOLockLock(c->lock);
    assert(execbuffer(c,in,payload,out)==0);
    IOLockUnlock(c->lock);
    return out.fence;
}
int main(int argc, char **argv) {
    assert(argc==2); const bool idle=!strcmp(argv[1],"idle-client");
    setup(); owner=make_client(1,"WindowServer");
    for (unsigned i=0;i<LargeSlots;++i) {
        assert(client_submit(owner)==i+1);
        tickets[i]=owner->pending[owner->pendingCount-1].ticket;
    }
    Client *submitter=owner;
    if (idle) {
        // The owner stays idle after all twelve responses; another client needs a large slot.
        return_large_commands(); measured_stall();
        submitter=make_client(2,"submitter");
    }
    // For the same-client case, responses arrive only after execbuffer's initial
    // reapPending has run and post sleeps. Completing before that reap would hide the bug.
    onSleep=host_progress_while_waiting;
    try {
        assert(client_submit(submitter)==(idle ? 1u : 13u));
    } catch (const Stalled &) {
        printf("FAIL %s: submission still waiting at 225 s; small=244/0/0/0 large=0/0/12/0 in_flight=0 WindowServer.pending=12\n",argv[1]);
        return 1;
    }
    assert(owner->completed[0]==12 && owner->pendingCount==(idle ? 0u : 1u));
    assert(submitter->pendingCount==1 && droidvm_virtio_gpu_in_flight==1);
    unsigned freeLarge=0, postedLarge=0;
    for (unsigned i=Large;i<Slots;++i) { freeLarge+=slots[i].state==Free; postedLarge+=slots[i].state==Posted; }
    assert(freeLarge==11 && postedLarge==1 && !droidvm_virtio_gpu_timeouts);
    printf("PASS %s: submission returned; owner.completed=12 large=11/1/0/0 elapsed_ms=%llu\n",
           argv[1],static_cast<unsigned long long>(clockNs/1000000));
}
'''
(build / "test.cpp").write_text(test)
binary = build / "gpu-slots"
subprocess.run(["aarch64-linux-gnu-g++", "-std=c++17", "-O2", "-static", "-ffunction-sections",
                "-fdata-sections", "-Wl,--gc-sections", "-I" + str(build), "-I" + str(source), "-I" + str(abi),
                str(build / "test.cpp"), "-o", str(binary)], check=True)
failed = False
for case in ("same-client", "idle-client"):
    failed |= subprocess.run(["qemu-aarch64", str(binary), case], timeout=30).returncode != 0
sys.exit(int(failed))
