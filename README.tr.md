# Headphones Control: Linux için kulaklık kontrolü

[English](README.md)

**Kulaklığının şarjını gör, gürültü engellemeyi değiştir. Her Linux masaüstünde, telefon uygulaması olmadan.**

| KDE Plasma, tepsi simgesi | GNOME, hızlı ayarlar |
|---|---|
| <img src="docs/kde.png" width="400" alt="KDE Plasma'da tepsi menüsü: iki kulaklığın ve kutunun şarjı, gürültü modları"> | <img src="docs/demo.gif" width="300" alt="GNOME hızlı ayarları: sol, sağ ve kutu şarjı, gürültü modları arasında geçiş"> |

*Otomatik testlerde, sahte kulaklıkla çekildi*

- Sol, sağ ve kutu şarjı ayrı ayrı; kulak üstü modellerde tek değer. Şarj azalınca uyarır.
- Gürültü engelleme / uyarlamalı / normal / şeffaf: kulaklıkta hangisi varsa.
- Bağlan / kes düğmesi. İlk deneme takılırsa kendisi yeniden dener.
- KDE Plasma, Cinnamon, XFCE, MATE, LXQt ve diğerleri için tepsi simgesi, GNOME için hızlı ayarlar eklentisi,
  hepsi için `headphonectl` komutu.

## Kurulum

**Ubuntu, Debian, Mint, Pardus ve Debian tabanlı diğerleri** (Ubuntu 22.04, Debian 12 ve sonrası):

```bash
wget https://github.com/Zaz1324/gnome-headphones-control/releases/latest/download/headphones-control.deb
sudo apt install ./headphones-control.deb
```

**Fedora, Arch, openSUSE ve diğerleri**, root gerekmez:

```bash
git clone https://github.com/Zaz1324/gnome-headphones-control.git
cd gnome-headphones-control
./install.sh
```

Oturumu kapatıp aç, tepsi simgesi kendiliğinden gelir. GNOME'da (46-51) `.deb` kurduysan eklentiyi şöyle aç:
`gnome-extensions enable headphones-control@zaz1324.github.io`

Kaldırma: `sudo apt remove headphones-control` ya da `./install.sh remove`.

Kısayol için masaüstünün klavye ayarlarında bir tuşa `headphonectl next` komutunu ata.
GNOME eklentisinde `Super+Shift+N` hazır gelir.

## Desteklenen kulaklıklar

Gerçek cihazda yalnızca **Redmi Buds 6 Lite** denendi. Diğer sürücüler aşağıdaki açık kaynaklı
projelerden uyarlandı ve kayıtlı ya da elle hazırlanmış verilerle sınandı; çalışmaları beklenir
ama garanti değildir. Sorun görürsen bir issue aç.

**Başka bir modelin mi var?** [Beş dakikada kaydet](CONTRIBUTING.md#record-your-headphones), kod yazman gerekmez.
Testler modelinin bozulmamasını sağlar. [Aranan modeller](WANTED.md)

| Marka | Modeller | Şarj | Gürültü modu |
|---|---|---|---|
| Redmi | Buds 3 Pro, 5 Pro, 6, 6 Lite, 6 Pro | ✓ | ✓ |
| Redmi | Buds 4 Active, 6 Active, 6 Play, 8 Active, 8 Lite | ✓ | – |
| Apple | AirPods Pro 1/2/3, AirPods 4 ANC, AirPods 5, AirPods Max | ✓ | ✓ |
| Apple | AirPods 1/2/3/4 | ✓ | – |
| Samsung | Galaxy Buds, Buds+, Live, Pro, FE, Core, 2, 2 Pro, 3, 3 Pro, 3 FE, 4, 4 Pro | ✓ | ✓ |
| Sony | WH-1000XM2–XM6, WH-CH720N, ULT WEAR, WI-SP600N, WF-1000XM3–XM5, WF-SP800N, WF-C510, WF-C700N, WF-C710N, LinkBuds S | ✓ | ✓ |
| Sony | LinkBuds, WF-C500, WI-C100 | ✓ | – |
| Soundcore | Liberty 3 Pro, Liberty 4 NC, Life Tune, Life Tune XR, Q30, Space One, Sport X20, A30i, R50i NC, A2 NC, A3i, P2 Mini, P3, P3i, P30i, P31i, P40i, P41i, P42i | ✓ | ✓ |
| Soundcore | A1, AeroFit 2, K20i, P2, P2i, P20i, V20i | ✓ | – |
| Nothing / CMF | Ear (1), Ear (2), Ear (a), CMF Buds 2, 2a, 2 Plus, Pro 2 | ✓ | ✓ |
| Nothing | Ear (stick) | ✓ | – |
| Huawei / Honor | FreeBuds 4i, 5i, 6i, 7, 7i, Pro–Pro 5, SE 4 ANC, Studio; FreeLace Pro, Pro 2; FreeClip; HONOR Earbuds 2, S2, X10 Pro | ✓ | kulaklık bildirirse |
| Huawei | FreeBuds 3, SE, SE 2, FreeClip 2 | ✓ | – |
| Oppo / realme | realme Buds Air6 Pro, T200 | ✓ | ✓ |
| Oppo / realme | Enco Air, Air2, Buds2; realme Buds T100, T110 | ✓ | – |
| Bose | QC 35 | ✓ | engelleme / normal |
| Bose | NC 700 | ✓ | – |
| EarFun | Air Pro 4, Free Pro 3 | ✓ | ✓ |
| EarFun | Air S | ✓ | – |
| Moondrop | Space Travel 2, 2 Ultra | tek değer | ✓ |

**Listede olmayanlar** (JBL, Pixel Buds, OnePlus, Beats, Jabra, Sennheiser…): bağlan/kes ve
sistemin gördüğü tek şarj değeri çalışır. Kulaklık Google Fast Pair destekliyorsa sol, sağ ve
kutu ayrı görünür. Gürültü modu değişmez, çünkü protokolleri açık değil ya da burada yok.

Kutu, şarjını çoğu modelde yalnızca kulaklık içindeyken bildirir; diğer zamanlarda son görülen
değer gösterilir.

## Nasıl çalışır

| Dosya | İş |
|---|---|
| `desktop/` | Tepsi simgesi ve `headphonectl` komutu |
| `extension/extension.js` | GNOME eklentisi: menü, üst çubuk simgesi, kısayollar |
| `extension/device.js` | BlueZ'i izler, yardımcıyı kulaklık bağlıyken çalıştırır |
| `extension/prefs.js` | Ayarlar penceresi |
| `extension/helper/budsd.py` | Bağlantı, geçmiş, komutlar |
| `extension/helper/drivers/` | Her marka için bir sürücü |

Program sistemin diline uyar: Türkçe, İngilizce ve dokuz dil daha. Diğer dillerde İngilizce görünür. Çeviriler `extension/po/` içindedir.

Yeni marka eklemek: `drivers/base.py` içindeki `Driver` sınıfından türet, `drivers/__init__.py`
listesine ekle. Test: `python3 -m unittest discover -s tests`.

Geçmiş yalnızca bu bilgisayarda, `~/.local/state/redmi-buds/` içinde durur. Program internete bağlanmaz.

## Katkı

Herkes katkı gönderebilir. En kolayı, kod yazmadan [kulaklığını kaydetmek](CONTRIBUTING.md#record-your-headphones).
Diğer yollar: [CONTRIBUTING.md](CONTRIBUTING.md), en çok aranan işler: [WANTED.md](WANTED.md). Öneriler proje sahibinin onayıyla `main` dalına girer.

## Lisans

AGPL-3.0-or-later; bazı sürücüler GPL-3.0. Kaynaklar ve yazarlar: [CREDITS.md](CREDITS.md).
Marka adları yalnızca uyumluluğu belirtir, üreticilerle bağlantı yoktur.
