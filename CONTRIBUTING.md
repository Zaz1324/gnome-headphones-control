# Katkıda bulunmak

Herkes katkı gönderebilir: hata düzeltmesi, yeni kulaklık, çeviri, belge. Türkçe ya da İngilizce yazabilirsin.
*Contributions are welcome in Turkish or English.*

## Kod göndermek

1. Depoyu fork'la ve bir dal aç: `git switch -c duzeltme`
2. Değişikliğini yap, testleri çalıştır: `python3 -m unittest discover -s tests`
3. Dalını kendi fork'una gönder ve `main` dalına pull request aç.

`main` dalına kimse doğrudan yazamaz. Her öneri otomatik testten geçer ve proje sahibi
([Zaz1324](https://github.com/Zaz1324)) onaylayınca eklenir.

Kod yazmadan da yardım edebilirsin: kulaklığının çalışıp çalışmadığını
[bildir](https://github.com/Zaz1324/kulaklik-gnome/issues/new/choose). Redmi Buds 6 Lite dışındaki modeller
henüz gerçek cihazda denenmedi, bu yüzden her sonuç işe yarar.

## Denemek

Eklenti kanalı tuttuğu için önce onu kapat, sonra yardımcıyı elle çalıştır:

```bash
gnome-extensions disable redmi-buds@omar.local
bluetoothctl devices Connected
python3 extension/helper/budsd.py AA:BB:CC:DD:EE:FF "Kulaklık adı" --status
```

Arayüz değişiklikleri için `./install.sh` çalıştır, oturumu kapatıp aç.

## Yeni bir marka eklemek

1. `extension/helper/drivers/` içine bir dosya ekle ve `base.py` içindeki `Driver` sınıfından türet.
   En kısa örnek: `moondrop.py`.
2. Sınıfı `drivers/__init__.py` içindeki `BRANDS` listesine ekle.
3. `tests/` içine, mümkünse gerçek cihazdan kaydedilmiş verilerle test ekle.
4. Modeli `README.md` tablosuna yaz. Denemediysen belirt.

## Kurallar

- Yardımcı yalnızca Python standart kütüphanesini kullanır, eklenti internete bağlanmaz.
- Başka projeden alınan kodun lisansı AGPL-3.0 ile uyumlu olmalı (GPL-3.0, AGPL-3.0, MIT, BSD, Apache-2.0)
  ve kaynağı `CREDITS.md` dosyasında yazmalı.
- Gönderdiğin kod AGPL-3.0-or-later ile yayımlanır.
