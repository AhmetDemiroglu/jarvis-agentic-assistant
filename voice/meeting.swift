// Toplanti kaydi yardimcisi: bilgisayarda calan sesi (karsi taraf) 16 kHz tek kanal 16 bit ham dosyaya yazar.
// Ses, cikis aygitina gitmeden once alinir (Core Audio ses dokunusu, macOS 14.2+): kulaklik takiliyken de calisir.
// Mikrofon burada alinmaz: benim sesimi dinleyici kendi mikrofon akisindan yazar.
// Kullanim: meeting <sistem.pcm>
// stderr: ilk ses geldiginde "start <unix saniye>", saniyede bir "lvl <duzey>", hata olursa "err <neden>".
// stdin kapaninca ya da TERM gelince durur. Cikis aygiti degisirse 4 ile cikar: ust surec yeni parcayla yeniden baslatir.
// Izin: Gizlilik ve Guvenlik > "Yalnizca Sistem Sesi Kaydi". Ekran goruntusu alinmaz.
import AVFoundation
import CoreAudio
import Foundation

func say(_ s: String) {
    FileHandle.standardError.write((s + "\n").data(using: .utf8)!)
}

func fail(_ s: String, _ code: Int32 = 1) -> Never {
    say("err " + s)
    exit(code)
}

func addr(_ sel: AudioObjectPropertySelector) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: sel, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
}

func defaultOutput() -> AudioObjectID {
    var id = AudioObjectID(kAudioObjectUnknown)
    var size = UInt32(MemoryLayout<AudioObjectID>.size)
    var a = addr(kAudioHardwarePropertyDefaultOutputDevice)
    AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &size, &id)
    return id
}

func deviceUID(_ id: AudioObjectID) -> String? {
    var uid: Unmanaged<CFString>?
    var size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
    var a = addr(kAudioDevicePropertyDeviceUID)
    guard AudioObjectGetPropertyData(id, &a, 0, nil, &size, &uid) == noErr, let u = uid else { return nil }
    return u.takeRetainedValue() as String
}

guard CommandLine.arguments.count == 2 else { fail("kullanim: meeting <sistem.pcm>", 2) }
let path = CommandLine.arguments[1]
FileManager.default.createFile(atPath: path, contents: nil)
guard let fh = FileHandle(forWritingAtPath: path) else { fail("dosya acilamadi", 2) }

// 1. Tum sureclerin sesini karistirip veren dokunus. Ses kisilmaz: kullanici duymaya devam eder.
let desc = CATapDescription(stereoGlobalTapButExcludeProcesses: [])
desc.uuid = UUID()
desc.name = "Jarvis toplanti kaydi"
desc.isPrivate = true
desc.muteBehavior = .unmuted
var tapID = AudioObjectID(kAudioObjectUnknown)
var st = AudioHardwareCreateProcessTap(desc, &tapID)
guard st == noErr, tapID != kAudioObjectUnknown else { fail("ses dokunusu acilamadi (\(st)): sistem sesi kaydi izni yok olabilir") }

var asbd = AudioStreamBasicDescription()
var asbdSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
var fmtAddr = addr(kAudioTapPropertyFormat)
st = AudioObjectGetPropertyData(tapID, &fmtAddr, 0, nil, &asbdSize, &asbd)
guard st == noErr, let inFmt = AVAudioFormat(streamDescription: &asbd) else { fail("dokunus bicimi okunamadi (\(st))") }
let outFmt = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!
guard let conv = AVAudioConverter(from: inFmt, to: outFmt) else { fail("donusturucu kurulamadi") }

// 2. Dokunusu okuyabilmek icin gecici, ozel bir birlesik aygit. Saat, o anki cikis aygitindan gelir.
let outDev = defaultOutput()
guard let outUID = deviceUID(outDev) else { fail("cikis aygiti bulunamadi") }
let aggDesc: [String: Any] = [
    kAudioAggregateDeviceNameKey: "Jarvis toplanti kaydi",
    kAudioAggregateDeviceUIDKey: UUID().uuidString,
    kAudioAggregateDeviceMainSubDeviceKey: outUID,
    kAudioAggregateDeviceIsPrivateKey: true,
    kAudioAggregateDeviceIsStackedKey: false,
    kAudioAggregateDeviceTapAutoStartKey: true,
    kAudioAggregateDeviceSubDeviceListKey: [[kAudioSubDeviceUIDKey: outUID]],
    kAudioAggregateDeviceTapListKey: [[kAudioSubTapDriftCompensationKey: true, kAudioSubTapUIDKey: desc.uuid.uuidString]],
]
var aggID = AudioObjectID(kAudioObjectUnknown)
st = AudioHardwareCreateAggregateDevice(aggDesc as CFDictionary, &aggID)
guard st == noErr else {
    AudioHardwareDestroyProcessTap(tapID)
    fail("birlesik aygit kurulamadi (\(st))")
}

var tb = mach_timebase_info_data_t()
mach_timebase_info(&tb)
var baseHost: UInt64 = 0
var written: Int64 = 0
var sumSq = 0.0
var count = 0
let lock = NSLock()
let ioQueue = DispatchQueue(label: "meeting.io")
var procID: AudioDeviceIOProcID?

st = AudioDeviceCreateIOProcIDWithBlock(&procID, aggID, ioQueue) { _, inData, inTime, _, _ in
    guard let pcm = AVAudioPCMBuffer(pcmFormat: inFmt, bufferListNoCopy: inData, deallocator: nil), pcm.frameLength > 0 else { return }
    let host = inTime.pointee.mHostTime
    if baseHost == 0 {
        baseHost = host
        say(String(format: "start %.3f", Date().timeIntervalSince1970))
    }
    let cap = AVAudioFrameCount(Double(pcm.frameLength) * 16000.0 / inFmt.sampleRate) + 256
    guard let out = AVAudioPCMBuffer(pcmFormat: outFmt, frameCapacity: cap) else { return }
    var fed = false
    var err: NSError?
    conv.convert(to: out, error: &err) { _, status in
        if fed {
            status.pointee = .noDataNow
            return nil
        }
        fed = true
        status.pointee = .haveData
        return pcm
    }
    let n = Int(out.frameLength)
    guard n > 0, let ch = out.int16ChannelData else { return }
    lock.lock()
    defer { lock.unlock() }
    // Hiza: dosyadaki konum, ilk sesten beri gecen sureye esit kalir. Ses gelmeyen aralik sessizlikle doldurulur.
    let secs = Double(host &- baseHost) * Double(tb.numer) / Double(tb.denom) / 1e9
    let want = Int64(secs * 16000.0)
    if want > written + 1600 {
        let gap = Int(min(want - written, 16000 * 600))
        fh.write(Data(count: gap * 2))
        written += Int64(gap)
    }
    fh.write(Data(bytes: ch[0], count: n * 2))
    written += Int64(n)
    for i in 0..<n {
        let v = Double(ch[0][i]) / 32768.0
        sumSq += v * v
    }
    count += n
}
guard st == noErr, procID != nil else { fail("ses okuyucu kurulamadi (\(st))") }
st = AudioDeviceStart(aggID, procID)
guard st == noErr else { fail("kayit baslatilamadi (\(st)): sistem sesi kaydi izni yok olabilir") }

func finish(_ code: Int32) -> Never {
    AudioDeviceStop(aggID, procID)
    if let p = procID { AudioDeviceDestroyIOProcID(aggID, p) }
    AudioHardwareDestroyAggregateDevice(aggID)
    AudioHardwareDestroyProcessTap(tapID)
    try? fh.synchronize()
    exit(code)
}

signal(SIGTERM, SIG_IGN)
signal(SIGINT, SIG_IGN)
let sigs = [SIGTERM, SIGINT].map { sig -> DispatchSourceSignal in
    let src = DispatchSource.makeSignalSource(signal: sig, queue: .main)
    src.setEventHandler { finish(0) }
    src.resume()
    return src
}
DispatchQueue.global().async {       // ust surec kapanirsa (stdin biter) kayit da kapanir: sahipsiz kayit kalmaz
    while FileHandle.standardInput.availableData.count > 0 {}
    DispatchQueue.main.async { finish(0) }
}
// Kulaklik takildi ya da cikarildi: saat kaynagi degisir. Temiz cikilir, ust surec yeni parcayla yeniden baslatir.
var outAddr = addr(kAudioHardwarePropertyDefaultOutputDevice)
AudioObjectAddPropertyListenerBlock(AudioObjectID(kAudioObjectSystemObject), &outAddr, .main) { _, _ in
    if defaultOutput() != outDev {
        say("err cikis aygiti degisti")
        finish(4)
    }
}
let timer = DispatchSource.makeTimerSource(queue: .main)
timer.schedule(deadline: .now() + 1, repeating: 1)
timer.setEventHandler {
    lock.lock()
    let v = count > 0 ? (sumSq / Double(count)).squareRoot() : 0
    sumSq = 0
    count = 0
    lock.unlock()
    say(String(format: "lvl %.5f", v))
}
timer.resume()
say("ready")
_ = sigs
dispatchMain()
