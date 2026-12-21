// Jarvis cift yonlu ses yardimcisi: mikrofonu dinlerken ayni anda konusur ve kendi sesini mikrofondan siler.
//
// macOS'un "voice processing" katmani (FaceTime ve goruntulu aramalarin kullandigi yanki giderici) bu surecin
// CALDIGI sesi referans alir ve mikrofon sinyalinden cikarir. Boylece Jarvis konusurken kullanici araya girerse
// mikrofonda yalniz kullanicinin sesi kalir: soz kesme bu sayede guvenilir olur.
//
// Protokol (ikili, kucuk uclu):
//   stdin  : [1 bayt tur][4 bayt uzunluk][veri]
//            tur 1 = PCM int16 mono 24 kHz, siraya eklenir ve calinir
//            tur 2 = sus: calan ve siradaki ses atilir
//   stdout : mikrofon, PCM int16 mono 16 kHz, kesintisiz
//   stderr : satir olaylari: "ready", "idle" (siradaki ses bitti), "err ..."
//
// Derleme: voice/build-duplex.sh
import AVFoundation
import CoreAudio
import Foundation

setvbuf(stderr, nil, _IOLBF, 0)
signal(SIGPIPE, SIG_IGN)

// --watch: ses calmaz ve dinlemez. Varsayilan giris ya da cikis aygiti degisince (kulaklik takildi, hoparlor secildi)
// stdout'a "dev <giris> <cikis>" yazar. Dinleyici bunu gorunce mikrofonu ve yanki gidericiyi yeni aygitla yeniden acar.
if CommandLine.arguments.contains("--watch") {
    func current(_ sel: AudioObjectPropertySelector) -> AudioObjectID {
        var id = AudioObjectID(kAudioObjectUnknown)
        var size = UInt32(MemoryLayout<AudioObjectID>.size)
        var a = AudioObjectPropertyAddress(mSelector: sel, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &size, &id)
        return id
    }
    // Cikis aygitinin turu: kulaklikta (Bluetooth ya da kulaklik cikisi) hoparlor sesi mikrofona ulasmaz.
    func kind(_ dev: AudioObjectID) -> String {
        var t: UInt32 = 0
        var size = UInt32(MemoryLayout<UInt32>.size)
        var a = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyTransportType, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        AudioObjectGetPropertyData(dev, &a, 0, nil, &size, &t)
        if t == kAudioDeviceTransportTypeBluetooth || t == kAudioDeviceTransportTypeBluetoothLE { return "kulaklik" }
        var src: UInt32 = 0
        size = UInt32(MemoryLayout<UInt32>.size)
        var s = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyDataSource, mScope: kAudioObjectPropertyScopeOutput, mElement: kAudioObjectPropertyElementMain)
        if AudioObjectGetPropertyData(dev, &s, 0, nil, &size, &src) == noErr, src == 0x6864706E { return "kulaklik" }   // 'hdpn'
        return "hoparlor"
    }
    func rate(_ dev: AudioObjectID) -> Int {
        var r: Float64 = 0
        var size = UInt32(MemoryLayout<Float64>.size)
        var a = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyNominalSampleRate, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        AudioObjectGetPropertyData(dev, &a, 0, nil, &size, &r)
        return Int(r)
    }
    // Aygit ayni kalip hizi degisebilir: Bluetooth kulaklik, bir gorusme baslayinca muzik modundan (48 kHz) gorusme
    // moduna (16 kHz) gecer. Acik akislar o anda sessizlige duser (21 Aralik: 3 dakikalik kaydin 20. saniyesinden sonrasi
    // sifirdi). Hiz da satira yazilir ve saniyede bir yoklanir: degisince dinleyici akislari yeniden acar.
    var last = ""
    func report() {
        let i = current(kAudioHardwarePropertyDefaultInputDevice)
        let o = current(kAudioHardwarePropertyDefaultOutputDevice)
        let line = "dev \(i) \(o) \(kind(o)) \(rate(i)) \(rate(o))"
        if line != last {
            last = line
            print(line)
            fflush(stdout)
        }
    }
    let poll = DispatchSource.makeTimerSource(queue: .main)
    poll.schedule(deadline: .now() + 1, repeating: 1)
    poll.setEventHandler { report() }
    poll.resume()
    for sel in [kAudioHardwarePropertyDefaultInputDevice, kAudioHardwarePropertyDefaultOutputDevice] {
        var a = AudioObjectPropertyAddress(mSelector: sel, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        AudioObjectAddPropertyListenerBlock(AudioObjectID(kAudioObjectSystemObject), &a, .main) { _, _ in report() }
    }
    report()
    DispatchQueue.global().async {       // ust surec kapaninca (stdin biter) bu da kapanir
        while FileHandle.standardInput.availableData.count > 0 {}
        exit(0)
    }
    RunLoop.main.run()
}

let engine = AVAudioEngine()
let player = AVAudioPlayerNode()
let input = engine.inputNode

let useVP = !CommandLine.arguments.contains("--no-vp")
fputs("step input-node\n", stderr)
do {
    if useVP {
        if CommandLine.arguments.contains("--via-out") {
            let o = engine.outputNode
            fputs("step out-before \(o.outputFormat(forBus: 0))\n", stderr)
            try o.setVoiceProcessingEnabled(true)
        } else {
            try input.setVoiceProcessingEnabled(true)
        }
    }
    fputs("step vp-set\n", stderr)
} catch {
    fputs("err voice-processing \(error.localizedDescription)\n", stderr)
    exit(2)
}
if #available(macOS 14.0, *) {
    // Baska uygulamalarin sesi (muzik, video) Jarvis dinlerken kisilmasin.
    input.voiceProcessingOtherAudioDuckingConfiguration =
        AVAudioVoiceProcessingOtherAudioDuckingConfiguration(enableAdvancedDucking: false, duckingLevel: .min)
}

let playFormat = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 24000, channels: 1, interleaved: false)!
engine.attach(player)
engine.connect(player, to: engine.mainMixerNode, format: playFormat)
// Ses isleme acikken cikis dugumunun bicimi cihazla ayni olmali: karistirici cikisa cihazin kendi bicimiyle baglanir.
let outFormat = engine.outputNode.outputFormat(forBus: 0)
fputs("step out-format \(outFormat) in-of-out \(engine.outputNode.inputFormat(forBus: 0)) vp-in \(input.isVoiceProcessingEnabled) vp-out \(engine.outputNode.isVoiceProcessingEnabled)\n", stderr)
// Olcum (20 Aralik): ses isleme acikken cikis dugumunun bicimi bos geliyor ve motor -10875 ile baslamiyor.
// Karistirici cikisa mikrofonun ornekleme hiziyla (48 kHz), iki kanalla acikca baglaninca basliyor.
let hw = input.outputFormat(forBus: 0).sampleRate
// Denendi (21 Aralik): cikis dugumunun bildirdigi 44,1 kHz ile baglaninca motor -10875 ile baslamiyor. Mikrofonun hizi kalir.
engine.connect(engine.mainMixerNode, to: engine.outputNode, format: AVAudioFormat(standardFormatWithSampleRate: hw > 0 ? hw : 48000, channels: 2)!)

let inFormat = input.outputFormat(forBus: 0)
let micFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!
guard let converter = AVAudioConverter(from: inFormat, to: micFormat) else {
    fputs("err converter \(inFormat)\n", stderr)
    exit(3)
}
if inFormat.channelCount > 1 {
    converter.channelMap = [0]      // islenmis ses ilk kanaldadir
}

let showLevels = CommandLine.arguments.contains("--levels")
var levelCount = 0
// --probe: ses isleme gercekten ses veriyor mu? Mikrofondan 10 parca gelirse 0 ile, 6 saniyede gelmezse 6 ile cikar.
// Motor "basladi" dese de ses akmayabiliyor (aygit degisiminden sonra goruldu): dinleyici gecmeden once bununla yoklar.
let probing = CommandLine.arguments.contains("--probe")
var probeCount = 0
if probing {
    DispatchQueue.global().asyncAfter(deadline: .now() + 6) {
        fputs("probe fail\n", stderr)
        exit(6)
    }
}
let out = FileHandle.standardOutput
input.installTap(onBus: 0, bufferSize: 1024, format: CommandLine.arguments.contains("--nil-tap") ? nil : inFormat) { buffer, _ in
    if probing {
        probeCount += 1
        if probeCount >= 10 {
            fputs("probe ok\n", stderr)
            exit(0)
        }
        return
    }
    if showLevels, let ch = buffer.floatChannelData {
        levelCount += 1
        if levelCount % 24 == 0 {
            var parts: [String] = []
            for c in 0..<Int(buffer.format.channelCount) {
                var sum: Float = 0
                for i in 0..<Int(buffer.frameLength) { sum += ch[c][i] * ch[c][i] }
                parts.append(String(format: "%.5f", (sum / Float(max(1, buffer.frameLength))).squareRoot()))
            }
            fputs("lvl " + parts.joined(separator: " ") + "\n", stderr)
        }
    }
    let capacity = AVAudioFrameCount(Double(buffer.frameLength) * 16000.0 / inFormat.sampleRate) + 64
    guard let dst = AVAudioPCMBuffer(pcmFormat: micFormat, frameCapacity: capacity) else { return }
    var fed = false
    var error: NSError?
    converter.convert(to: dst, error: &error) { _, status in
        if fed {
            status.pointee = .noDataNow
            return nil
        }
        fed = true
        status.pointee = .haveData
        return buffer
    }
    if dst.frameLength > 0, let p = dst.int16ChannelData {
        let data = Data(bytes: p[0], count: Int(dst.frameLength) * 2)
        do {
            try out.write(contentsOf: data)
        } catch {
            exit(0)     // okuyan kapandi
        }
    }
}

fputs("step starting \(inFormat)\n", stderr)
engine.prepare()
do {
    try engine.start()
} catch {
    fputs("err start \(error.localizedDescription)\n", stderr)
    exit(4)
}
player.play()
fputs("ready in=\(Int(inFormat.sampleRate))Hz/\(inFormat.channelCount)ch\n", stderr)

let lock = NSLock()
var pending = 0
var generation = 0

func schedule(_ bytes: Data) {
    let frames = bytes.count / 2
    guard frames > 0, let buf = AVAudioPCMBuffer(pcmFormat: playFormat, frameCapacity: AVAudioFrameCount(frames)) else { return }
    buf.frameLength = AVAudioFrameCount(frames)
    let dst = buf.floatChannelData![0]
    bytes.withUnsafeBytes { raw in
        let src = raw.bindMemory(to: Int16.self)
        for i in 0..<frames {
            dst[i] = Float(Int16(littleEndian: src[i])) / 32768.0
        }
    }
    lock.lock()
    pending += 1
    let gen = generation
    lock.unlock()
    player.scheduleBuffer(buf, completionCallbackType: .dataPlayedBack) { _ in
        lock.lock()
        var idle = false
        if gen == generation {
            pending -= 1
            idle = pending == 0
        }
        lock.unlock()
        if idle {
            fputs("idle\n", stderr)
        }
    }
}

func readExact(_ handle: FileHandle, _ count: Int) -> Data? {
    var data = Data()
    while data.count < count {
        guard let chunk = try? handle.read(upToCount: count - data.count), !chunk.isEmpty else { return nil }
        data.append(chunk)
    }
    return data
}

let reader = Thread {
    let stdin = FileHandle.standardInput
    while true {
        guard let head = readExact(stdin, 5) else { exit(0) }
        let kind = head[0]
        let length = Int(head[1]) | Int(head[2]) << 8 | Int(head[3]) << 16 | Int(head[4]) << 24
        var payload = Data()
        if length > 0 {
            guard let body = readExact(stdin, length) else { exit(0) }
            payload = body
        }
        if kind == 1 {
            schedule(payload)
        } else if kind == 2 {
            lock.lock()
            generation += 1
            pending = 0
            lock.unlock()
            player.stop()
            player.play()
            fputs("idle\n", stderr)
        }
    }
}
if !probing {
    reader.start()      // yoklamada komut okunmaz: stdin bos oldugu icin hemen cikardi
}
RunLoop.main.run()
