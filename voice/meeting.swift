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
guard st == noErr, AVAudioFormat(streamDescription: &asbd) != nil else { fail("dokunus bicimi okunamadi (\(st))") }
let outFmt = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!
// Dokunusun bildirdigi hiz her zaman gercek akis hizi degildir. Olcum (21 Aralik, Bluetooth kulaklik, gorusme modunda):
// ses bildirilenden yavas akiyordu, kayit 60 ms ses ve 100 ms bosluk seklinde parcalandi ve anlasilmaz cikti.
// Bu yuzden hiz ilk saniyede olculur (gelen ornek sayisi / gecen sure) ve donusturucu olculen hizla kurulur.
var inFmt: AVAudioFormat!
var conv: AVAudioConverter!
var calFrames: Double = 0
var calHost: UInt64 = 0
var calSample: Double = 0
var calSeen = 0
var calDone = false
let rates: [Double] = [8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000, 88200, 96000]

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
    let host = inTime.pointee.mHostTime
    func build(_ rate: Double) -> Bool {
        var fixed = asbd
        fixed.mSampleRate = rate
        guard let f = AVAudioFormat(streamDescription: &fixed), let c = AVAudioConverter(from: f, to: outFmt) else { return false }
        inFmt = f
        conv = c
        return true
    }
    if conv == nil {
        // Ilk parcada aygitin bildirdigi hizla hemen baslanir: konusmanin basi kaybolmaz (olcum bitene kadar beklemek
        // ilk 1,5 saniyeyi yutuyordu, provada "Merhaba, toplantiya" dusmustu). Hiz arkada ayrica olculur.
        var nominal: Float64 = 0
        var nsize = UInt32(MemoryLayout<Float64>.size)
        var naddr = addr(kAudioDevicePropertyNominalSampleRate)
        AudioObjectGetPropertyData(aggID, &naddr, 0, nil, &nsize, &nominal)
        let first = nominal > 0 ? nominal : asbd.mSampleRate
        guard build(first) else {
            say("err donusturucu kurulamadi")
            exit(5)
        }
        say(String(format: "rate %.0f aygit %.0f dokunus %.0f", first, nominal, asbd.mSampleRate))
    }
    if !calDone {
        // Dogrulama: ilk yarim saniye atlanir (Bluetooth acilirken parcalar duzensiz gelir), sonraki 1 saniyede aygitin
        // ornek sayaci saate bolunur. Kullanilan hizdan %15'ten fazla sapiyorsa donusturucu olculen hizla yeniden kurulur.
        calSeen += 1
        let t = Double(host) * Double(tb.numer) / Double(tb.denom) / 1e9
        if calSeen == 1 {
            calFrames = t
        } else if calHost == 0 {
            if t - calFrames >= 0.5 {
                calHost = host
                calSample = inTime.pointee.mSampleTime
            }
        } else {
            let elapsed = Double(host &- calHost) * Double(tb.numer) / Double(tb.denom) / 1e9
            if elapsed >= 1.0 {
                calDone = true
                let measured = (inTime.pointee.mSampleTime - calSample) / elapsed
                if measured > 0 && abs(measured - inFmt.sampleRate) / inFmt.sampleRate > 0.15 {
                    let snapped = rates.min(by: { abs($0 - measured) < abs($1 - measured) }) ?? inFmt.sampleRate
                    if build(snapped) {
                        say(String(format: "rate %.0f duzeltildi olculen %.0f", snapped, measured))
                    }
                }
            }
        }
    }
    guard let pcm = AVAudioPCMBuffer(pcmFormat: inFmt, bufferListNoCopy: inData, deallocator: nil), pcm.frameLength > 0 else { return }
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
var firstRate: Float64 = 0
timer.setEventHandler {
    // Cikis aygitinin hizi degistiyse (kulaklik gorusme moduna gecti ya da cikti) bu akis sessizlige duser:
    // temiz cikilir, ust surec yeni parcayla ve yeni hizla yeniden baslatir.
    var r: Float64 = 0
    var rsize = UInt32(MemoryLayout<Float64>.size)
    var raddr = addr(kAudioDevicePropertyNominalSampleRate)
    AudioObjectGetPropertyData(outDev, &raddr, 0, nil, &rsize, &r)
    if firstRate == 0 { firstRate = r } else if r > 0 && r != firstRate {
        say("err cikis hizi degisti \(Int(firstRate)) -> \(Int(r))")
        finish(4)
    }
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
