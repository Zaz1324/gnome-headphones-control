# Redmi Buds – GNOME hızlı ayarlar eklentisi

Redmi Buds 6 Lite ile Ubuntu 26.04 / GNOME 50 üzerinde denendi.

- Sol, sağ ve kutu şarjı ayrı ayrı. Görülen son değerler saatiyle saklanır.
- Gürültü engelleme / normal / şeffaf mod: menüden veya `Super+Shift+N` ile.
- Dokunma ataması ve klavye kısayolları: menü → "Dokunma ve kısayol ayarları".
- Bağlan / kes düğmesi. İlk deneme takılırsa kendisi yeniden dener.

## Kurulum

```bash
git clone https://github.com/Zaz1324/redmi-buds-gnome.git
cd redmi-buds-gnome
./install.sh
```

Sonra oturumu kapatıp aç. GNOME 49 veya 50 ve Python 3 gerekir, root gerekmez.
Kaldırma: `./install.sh remove`.

## Desteklenen kulaklıklar

Eklenti, adında "Redmi Buds" geçen eşleşmiş kulaklıkları tanır. Gerçek cihazda yalnızca
**Redmi Buds 6 Lite** denendi. Diğerleri aynı Xiaomi protokolünü (`0xFD2D` servisi) kullandığı
için çalışması beklenen modellerdir.

| Model | Durum | Gürültü modları |
|---|---|---|
| Redmi Buds 6 Lite | Denendi | Var |
| Redmi Buds 6 | Denenmedi | Var |
| Redmi Buds 6 Pro | Denenmedi | Var |
| Redmi Buds 5 Pro | Denenmedi | Var |
| Redmi Buds 3 Pro | Denenmedi | Var |
| Redmi Buds 4 Active | Denenmedi | Yok |
| Redmi Buds 6 Active | Denenmedi | Yok |
| Redmi Buds 6 Play | Denenmedi | Yok |
| Redmi Buds 8 Active | Denenmedi | Yok |
| Redmi Buds 8 Lite | Denenmedi | Yok |

Liste Gadgetbridge'in tanıdığı modellerden ve Buds 6 / 6 Play için yazılmış açık kaynaklı
istemcilerden derlendi. Gürültü modu olmayan modellerde mod düğmeleri çalışmaz. Adı
"Redmi Buds" olmayan kulaklıklar (Xiaomi Buds, AirDots, başka markalar) desteklenmez.

## Nasıl çalışır

| Dosya | İş |
|---|---|
| `extension/extension.js` | Menü, üst çubuk simgesi, kısayollar |
| `extension/device.js` | BlueZ'i izler, yardımcıyı kulaklık bağlıyken çalıştırır |
| `extension/prefs.js` | Ayarlar penceresi |
| `extension/helper/budsd.py` | Kulaklıkla RFCOMM üzerinden konuşur, geçmişi yazar |
| `extension/helper/protocol.py` | Mesaj biçimi ve el sıkışma |

Geçmiş: `~/.local/state/redmi-buds/`. Test: `python3 tests/test_protocol.py`.

Kutu, şarjını yalnızca kulaklık kutudayken bildirir; diğer zamanlarda son görülen değer gösterilir.

## Kaynak ve lisans

Protokol [Gadgetbridge](https://codeberg.org/Freeyourgadget/Gadgetbridge) ve
[redmi-buds-pc](https://github.com/0xKahli/redmi-buds-pc) projelerinden uyarlandı (AGPL-3.0),
bu yüzden bu eklenti de AGPL-3.0-or-later. Dokunma kodları için
[redmibuds4linux](https://github.com/igwtech/redmibuds4linux) belgelerinden yararlanıldı.
Xiaomi ile bağlantısı yoktur.
