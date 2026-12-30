# Audit Frea sebagai koordinator

**Baseline** · `b1f431e` pada branch `main`, Python 3.13, Linux. Audit ini menilai perilaku sebelum perbaikan.

**Rekomendasi sebelum perbaikan** · Tunda penggunaan YOLO untuk otomasi lewat pipe dan pemrosesan proyek berbeda dalam satu proses. Prioritaskan kontrol izin, isolasi konteks, dan konsistensi tujuan pengiriman data. Untuk uji manual, gunakan `src/frea --ask` dalam proses baru per proyek, cek `/status` dan `/agents status`, lalu gunakan template tepercaya. Bila konteks sensitif, set `coordinator.reuse` ke `false`.

**Verifikasi setelah perbaikan** · Dua temuan P0 dan empat P1 sudah ditangani. Tes regresi ada di [test_coordinator.py](../tests/test_coordinator.py). CLI lokal mengembalikan ASK untuk kedua perintah penurunan izin dan kode 2 untuk perintah izin yang salah. Uji HC dan provider menggunakan simulasi offline. Perbandingan snapshot terminal dapat melewatkan hasil identik atau menyertakan ulang teks yang digambar ulang. Tiga temuan P2 juga sudah ditangani. Hasil pengukuran ulang tercantum di bawah.

## Cara mengulang audit

Dari root repo setelah [setup](../README.md#quick-start) dan pemasangan dependensi pengembangan, jalankan:

```sh
source .venv/bin/activate
ruff check .
HOME=$(mktemp -d) pytest -q --deselect tests/test_commands.py::test_handle_slash_command_skills --deselect tests/test_providers.py::test_get_vault_secret_live
python -m scripts.audit_coordinator
```

Hasil baseline mencakup 210 tes lulus dan dua pengecualian sesuai CI. [Skrip diagnostik](../scripts/audit_coordinator.py) mencetak observasi dan pengukuran, bukan putusan lulus atau gagal. Skrip memakai provider, worker, klien MCP, dan keluaran proses sintetis. Tidak ada prompt atau kredensial yang dikirim ke layanan eksternal. Uji pipe dan tampilan 80 × 22 juga dijalankan langsung pada executable. Herdr Core tidak tersedia di PATH. Login eksternal, pengiriman ke model berbayar, serta integrasi antarterminal HC sungguhan belum diuji.

## P0 — Penghalang otomasi tanpa pengawasan

### 1. Perintah menonaktifkan YOLO ditolak dalam pipe

[REPL](../src/tui.py#L1728) memproses input non-TTY melalui handler berbeda dari TUI. [Loop input](../src/tui.py#L1841) mengembalikan status sukses ketika keluar meskipun perintah tidak dikenali.

```sh
printf '/yolo off\n/mode ask\n/usage\n/agents status\n/exit\n' | HOME=$(mktemp -d) FREA_HELA_PREFIX=off src/frea --yolo
```

Keempat perintah pertama menghasilkan `Unknown command`. Exit code proses adalah 0. Pemeriksaan executor di dalam proses memastikan mode masih `yolo` setelah kedua perintah izin. Uji ini tidak menjalankan tugas setelah penolakan. Dalam terminal interaktif, `/yolo off` berhasil menampilkan ASK.

**Perbaikan dan uji penerimaan** · Satukan perubahan kebijakan untuk TUI dan pipe. Bila perubahan ke mode lebih ketat gagal, hentikan input sebelum tugas berikutnya dan kembalikan exit code nonnol. Uji kedua alias dengan tool tiruan yang mencatat apakah konfirmasi muncul.

### 2. Worker lama bertahan setelah konteks pipe direset

[Perintah /new](../src/commands.py#L73) mengosongkan riwayat dan [pergantian model](../src/tui.py#L1654) mengubah provider. Keduanya melewatkan [reset TUI](../src/tui.py#L1075) pada jalur pipe. [Pemakaian ulang worker](../src/herdr.py#L473) kemudian membaca hingga 80 baris terminal. Pemeriksaan direktori dan template tidak membedakan dua percakapan di proyek yang sama.

Dalam simulasi, setelah `/new` jumlah pesan adalah 0, tetapi pemetaan reviewer ke t1 tetap ada. Setelah `/model gpt-4o`, pemetaan masih ada. Pada `/coordinate @reviewer look again`, pesan tool untuk provider tiruan berikutnya memuat penanda `OLD TURN` dan `NEW TURN`. Ini membuktikan jalur perpindahan konteks, tanpa bukti data nyata sudah terkirim.

**Perbaikan dan uji penerimaan** · Pusatkan reset worker dan riwayat dalam satu operasi. Ikat worker ke identitas percakapan dan batasi laporan pada hasil turn aktif. Uji reset dan perpindahan model secara terpisah. Pastikan penanda lama tidak ada di payload provider baru dan terminal lama tidak otomatis dihentikan.

## P1 — Ketepatan orkestrasi

### 3. Pilihan provider berubah untuk ID model yang sama

[Startup](../src/main.py#L72) menyerahkan ID utuh ke [resolver](../src/providers.py#L338). [Perintah /model](../src/tui.py#L1654) memisahkan awalan sebelum memanggil resolver. Provider berikut didapat dari objek klien tanpa permintaan jaringan.

| ID | Startup | Pergantian model |
|---|---|---|
| `openai/gpt-4o` | OpenRouter | OpenAI |
| `google/gemini-2.5-flash` | OpenRouter | Gemini |
| `gpt-4o` | OpenAI | OpenAI |
| `openrouter/auto` | OpenRouter | OpenRouter |
| `kilo/auto` | Kilo | Kilo |
| `zen/abc` | OpenCode | OpenCode |

Dampaknya mencakup endpoint, kredensial, tagihan, atau model yang ditolak karena ID masih berawalan. Gunakan satu resolver untuk kedua jalur, tampilkan provider dan ID efektif sebelum mengirim, serta uji kesamaan endpoint dan ID untuk setiap pasangan.

### 4. Satu permintaan eksplisit dapat memulai tugas identik dua kali

[AgentLoop](../src/agent.py#L177) membuat panggilan pertama untuk `/coordinate`, kemudian menyerahkan laporan ke provider dengan tool delegasi tetap tersedia. Dalam skenario `reuse=false`, provider tiruan meminta kembali pasangan template dan tugas yang sama. Dua peluncuran terjadi dalam satu turn dan hasil akhir tetap sukses. Ini bergantung pada respons model. Batas tiga anak membatasi jumlah, tetapi tidak mencegah duplikasi.

**Perbaikan dan uji penerimaan** · Catat identitas tugas per turn. Tolak duplikasi yang sama atau gunakan laporan pertama. Tetap izinkan tindak lanjut yang berbeda. Verifikasi satu peluncuran untuk duplikat berurutan dan lintas batch.

### 5. Hasil tool pendek tersembunyi permanen di kartu

[TUI menutup kartu](../src/tui.py#L1333) setiap kali tool selesai. [Aturan lipat](../src/tui.py#L69) hanya mengizinkan perubahan untuk lebih dari dua baris. Kartu simulasi satu dan dua baris tidak dapat dibuka dengan klik. Kartu tiga baris berhasil. Ctrl+O bisa menyasar kartu lain karena melewati kartu pendek. Pesan izin ditolak dan status timeout bisa luput terbaca.

**Perbaikan dan uji penerimaan** · Tampilkan hasil pendek dan kegagalan secara langsung. Uji klik, Ctrl+O, dan isi yang benar-benar terlihat untuk 0, 1, 2, dan 3 baris.

### 6. Reload MCP dapat menghapus tool bawaan

[Registry](../src/executor.py#L117) membersihkan tool berdasarkan awalan nama. Saat klien simulasi bernama `delegate` hanya menyediakan `search`, reload tanpa klien menghapus `delegate_search`, `delegate_agent`, dan `delegate_team`. Dua nama terakhir adalah milik Frea.

**Perbaikan dan uji penerimaan** · Lacak kepemilikan setiap definisi per klien dan tolak benturan nama. Uji bahwa reload, disable, lalu enable tidak mengubah tool native.

## P2 — Performa, stabilitas, dan tampilan

- **Memori pekerjaan latar.** [JobRegistry](../src/tools.py#L288) menyimpan seluruh baris lalu menggabungkannya saat status dibaca. Input sintetis 4.096 baris menghasilkan 528.383 karakter tersimpan. Pemotongan tampilan 32 KiB terjadi belakangan. Batasi buffer berdasarkan byte, tandai pemotongan, dan keluarkan job selesai dengan kebijakan retensi.
- **Riwayat panjang.** [Renderer](../src/tui.py#L331) tetap mengunjungi semua kartu saat menghitung posisi dan menyusun cache. Sampel berikut menggunakan 50 iterasi setelah pemanasan, 20 baris per kartu, tanpa menggambar ke terminal. Ukur ulang di perangkat target karena beban mesin dan garbage collection memengaruhi p95.
- **Layout sempit.** Dari 3.999 ukuran sintetis (32–160 kolom, 10–40 baris), 212 melewati anggaran tinggi `height - 4` yang dipakai [tes layout](../tests/test_display.py). Semuanya pada 22 atau 23 baris. Capture 80 × 22 dengan HeLa nonaktif masih menampilkan seluruh pintasan. Selisih anggaran ini belum membuktikan konten terpotong. Pada lebar 40, footer sintetis `COORDINATOR · Delegating` menghilangkan model. Uji resize saat delegasi dan saat editor multiline terbuka.

| Kartu | Median | p95 |
|---:|---:|---:|
| 100 | 0,04 ms | 0,16 ms |
| 1.000 | 0,24 ms | 1,64 ms |
| 10.000 | 12,10 ms | 136,27 ms |

Pada 8 fps, anggaran satu frame sekitar 125 ms. p95 pada 10.000 kartu melampaui anggaran tersebut dalam sampel ini. Prioritaskan indeks tinggi kartu dan perbarui hanya rentang yang berubah. Targetkan p95 di bawah 10 ms sebelum biaya render terminal.

### Pengukuran ulang P2

Setelah indeks tinggi kartu dan pencarian biner diterapkan, p95 penyusunan token untuk 10.000 kartu adalah 0,04 ms pada satu pengukuran dengan cache hangat. Angka ini tidak mencakup gambar terminal, pengisian indeks awal, atau perubahan kartu lama. Output job sintetis yang tersimpan turun menjadi 32.768 byte. Seluruh 3.999 ukuran memenuhi anggaran layar sintetis. Tes tambahan memeriksa model pada lebar 40 kolom, perubahan tinggi kartu, pemotongan kedua aliran output, waktu selesai dan retensi job.

## Batas desain yang perlu diperhitungkan

- Prompt biasa dengan provider yang langsung memberi jawaban menghasilkan nol peluncuran HC. Gunakan `/coordinate` bila tugas harus melewati HC. Perintah itu menjamin percobaan delegasi, bukan keberhasilan worker.
- Dengan `turn_tokens=10`, laporan penggunaan 20 token pada respons akhir tetap menghasilkan sukses. [Pemeriksaan anggaran](../src/agent.py#L204) hanya memblokir panggilan tool selanjutnya. Ini sesuai [dokumentasi](configuration.md#worker-routing). Biaya anak tidak ikut dihitung.
- Dua permintaan pengguna terpisah setelah simulasi timeout menghasilkan dua peluncuran. Itu bukan retry otomatis dalam turn yang sama. Sebelum mengulang, periksa `/agents jobs`. Uji HC nyata perlu memastikan terminal yang masih bekerja, status idle, pembatalan, dan keluaran terlambat ditangani dengan benar.
- [Server MCP umum](../src/mcp.py#L40) mewarisi environment proses. Filter khusus hanya digunakan untuk HeLa. Gunakan server tepercaya, minimalkan kredensial di environment, lalu pertimbangkan daftar variabel per server. Audit ini tidak membaca nilai rahasia atau menguji eksfiltrasi.

## Urutan verifikasi rilis

1. Tambahkan tes regresi untuk kontrol izin dan reset konteks pada pipe serta TUI.
2. Samakan pemilihan provider, cegah tugas identik, dan uji isolasi registry saat reload.
3. Pastikan laporan pendek terlihat, ukur retensi job dan ulangi benchmark setelah optimasi.
4. Uji integrasi HC nyata dalam proyek sementara dengan dua template yang melaporkan status, termasuk timeout dan pembatalan. Jangan memakai hasil simulasi sebagai bukti keberhasilan integrasi langsung.
