"""Kamera listesi ve izin durumu (JSON). OpenCV kameralari uniqueID sirasiyla numaralar: ayni sira burada uretilir."""
import json

import AVFoundation as AV

devs = list(AV.AVCaptureDevice.devicesWithMediaType_(AV.AVMediaTypeVideo) or []) + list(AV.AVCaptureDevice.devicesWithMediaType_(AV.AVMediaTypeMuxed) or [])
rows = []
for d in devs:
    cont = False
    try:
        cont = bool(d.isContinuityCamera())
    except Exception:  # noqa: BLE001
        pass
    rows.append({"name": str(d.localizedName()), "uid": str(d.uniqueID()), "type": str(d.deviceType()), "continuity": cont,
                 "in_use": bool(d.isInUseByAnotherApplication())})
rows.sort(key=lambda r: r["uid"])
print(json.dumps({"auth": int(AV.AVCaptureDevice.authorizationStatusForMediaType_(AV.AVMediaTypeVideo)), "devices": rows}, ensure_ascii=False))
