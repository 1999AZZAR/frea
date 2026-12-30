# Audit Frea • TUI, pengalaman pengguna dan koneksi agen

> Catatan riset historis. Beberapa temuan dan usulan di bawah ini sudah diterapkan. Untuk penggunaan saat ini, lihat [panduan terminal](terminal.md).

## Audit ulang antarmuka terminal

Pengujian menggunakan output ANSI dari proses Frea dalam pseudo-terminal, lalu dirender dengan xterm.js dalam mode warna 24-bit. Profil minimal mencatat 87 alat HeLa pada saat pengujian. Jumlah ini dapat berubah sesuai instalasi.

| Masalah pada versi 07395e4 | Hasil pemeriksaan ulang |
|---|---|
| Logo dan area kosong | Saat sesi kosong, logo dua warna berada di tengah bersama lokasi proyek dan pintasan. Percakapan menggunakan header ringkas agar ruang baca tetap luas. |
| Model muncul dua kali dan bantuan terpotong | Satu footer menghitung lebar sel. Model muncul sekali pada 40×12, 80×24 dan 110×26. Label panjang disingkat dengan elipsis. |
| Kontras rendah | Warna teks sekunder berubah dari #808080 ke #b4b9cb. Fokus menggunakan penanda panah dan latar peach. |
| Katalog datar | /hela tools mengelompokkan alat berdasarkan organel. Pencarian genome menghasilkan 31 pilihan. Panah bawah memindahkan fokus dan Ctrl+C menutup dialog. |
| Pilihan agen sulit dibedakan | /connect memisahkan Native, External CLI dan API key. Latar dialog menutupi transkrip. Pada 40 kolom, deskripsi disembunyikan dan daftar bisa digulir. |
| Startup gagal ketika direktori konfigurasi hanya bisa dibaca | Pembacaan konfigurasi dapat memakai nilai bawaan ketika pembuatan direktori gagal. Penyimpanan tetap memerlukan izin tulis. |

Tes otomatis juga mencakup lebar karakter Unicode, label panjang, sesi eksternal dan kondisi tanpa HeLa. Pemeriksaan visual ini terbatas pada tema terminal gelap. Belum ada uji dengan pembaca layar atau terminal Windows. Hasil pemeriksaan awal di bawah disimpan untuk perbandingan.


## Pembaruan setelah implementasi

Temuan di bawah merekam kondisi awal. Lihat [README](../README.md) untuk perintah yang sudah tersedia. Frea kini memiliki sesi lokal dan dua konektor eksperimental, satu agen aktif per sesi. Perpindahan agen tidak meneruskan percakapan. Frea mengirim maksimal 20 pesan sukses sebelumnya dan tidak mengirim ulang keluaran alat lintas giliran. Riwayat lokal serta sesi sebelumnya tersedia di memori selama koneksi aktif.

TUI hanya memformat kartu di sekitar posisi baca dengan cadangan minimal 60 baris. Penghitungan posisi masih memindai metadata seluruh kartu dan satu kartu besar masih diformat utuh. Hasil pengukuran ulang metode di bagian performa pada mesin cloud yang sama

| Kartu | Baris per kartu | p95 awal (ms) | p95 sesudah (ms) |
|---:|---:|---:|---:|
| 10 | 1 | 0,05 | 0,033 |
| 100 | 1 | 0,26 | 0,149 |
| 1.000 | 1 | 4,22 | 1,427 |
| 1.000 | 20 | 39,41 | 1,746 |

Angka ini bergantung pada beban mesin. Latensi input keseluruhan, konsumsi CPU dan memori belum diukur. Uji PTY pada 40×12, 80×24 dan 120×32 mencakup pemilih agen, bantuan dan sesi baru. Server HTTP lokal menyimulasikan streaming, penolakan penulisan dan pembatalan. Tes subprocess memakai CLI tiruan. Codex asli diverifikasi sampai initialize dan account/read tanpa kredensial. Login pengguna, kuota langsung dan Gemini CLI asli belum diuji.

Batas saat ini mencakup pemulihan satu sesi sebelumnya, penghentian koneksi saat giliran eksternal dibatalkan, dan penantian I/O untuk pembatalan lokal. Mode reduced dan off sama-sama menghilangkan spinner. Integrasi paralel beberapa agen, impor riwayat akun, estimasi biaya dan klien ACP arbitrer tetap di luar implementasi ini.

## Catatan audit awal

Basis pemeriksaan `d4341f0` di Linux, Python 3.13.5. Dokumen ini memisahkan hasil uji, risiko dari pembacaan kode, dan usulan produk. Semua perintah baru di bagian desain masih berupa usulan.

## Keputusan produk

Pertahankan Frea sebagai terminal yang bisa menjalankan sesi lokal atau mengendalikan satu agen eksternal per sesi. Prioritas pertama adalah memastikan pengguna tahu **siapa menerima data, apa yang diingat, dan tindakan apa yang diizinkan**. Mulai integrasi eksternal dengan Codex karena sasaran utamanya pengguna ChatGPT. Gunakan Gemini CLI untuk memvalidasi apakah desain yang sama dapat dipakai lintas agen.

| Pilihan pengguna | Pemilik percakapan dan eksekusi | Koneksi | Implikasi |
|---|---|---|---|
| Frea + OpenAI API | AgentLoop dan ToolExecutor milik Frea | OPENAI_API_KEY | Biaya dan kuota API tersendiri. Cocok untuk persona dan tools Frea |
| Codex dengan ChatGPT | Codex app-server | Login yang dikelola Codex | Bergantung pada akses akun, kebijakan organisasi dan kuota Codex. Jangan menjanjikan impor riwayat ChatGPT |
| Gemini CLI | Proses Gemini CLI | Autentikasi yang ditawarkan agen melalui ACP | Fitur ditentukan saat negosiasi kemampuan |
| Server MCP | Agen yang sedang aktif tetap mengendalikan sesi | Konfigurasi server alat | Menambah alat. Tidak otomatis memberi akses akun atau sesi agen lain |

## Bukti dan cakupan

- Uji pseudo-terminal dengan HOME kosong pada 40×12, 80×24 dan 120×32. Jalankan `python src/main.py`, ketik `/help`, `/status`, lalu Ctrl+D. Ketiganya keluar dengan kode 0. Pada 40 kolom status kanan terpotong sampai angka awal jumlah alat. Pada 80 dan 120 kolom petunjuk Ctrl+O dan /help terlihat. Pengamatan berasal dari keluaran terminal. Belum ada uji pembaca layar, Windows, tmux atau pengguna nyata.
- Uji langsung `OpenCodeTUI._run_agent_task` dua kali dengan provider lokal yang mencatat pesan dan menjawab “ok”. Setelah pesan sistem disisihkan, masukan pertama hanya “alpha”, berikutnya hanya “repeat”. Riwayat UI berisi empat pesan. Setelah /clear tersisa nol kartu dan empat pesan.
- Saat onboarding, Ruff lulus dan pytest menghasilkan 143 lulus, dua dikecualikan sesuai CI. Uji lewat pipe masuk cabang lain di [tui.py](../src/tui.py#L986). Karena itu hasil tersebut belum cukup untuk menjamin interaksi layar penuh.
- Codex CLI 0.172.0-alpha.2 berhasil menjawab initialize melalui stdio dengan HOME dan CODEX_HOME sementara. Tidak melakukan login, mengirim prompt ke model, menjalankan tool eksternal atau mengukur biaya. Temuan ACP berasal dari skema dan panduan paket resmi. Belum ada sesi Gemini langsung.

## P0 • Perbaiki sebelum menghubungkan akun

### 1. Tujuan pengiriman data dapat berubah tanpa persetujuan

[providers.py L115–139](../src/providers.py#L115) dapat meneruskan messages dan tools ke Kilo saat status API tertentu gagal. Pemberitahuan baru ditambahkan sesudah respons jika ada teks. [OpenRouter L192–223](../src/providers.py#L192) juga memiliki jalur fallback lain untuk exception yang tidak diterjemahkan. Risiko mencakup isi berkas dalam hasil tool. Ini hasil inspeksi kode, tidak ada bukti transfer aktual dalam audit.

**Perbaikan** — kunci provider per sesi. Saat gagal tawarkan coba ulang, pilih tujuan lain dengan pratinjau konteks, atau batal. Larang perpindahan otomatis untuk sesi akun. Periksa juga header yang memakai identitas OpenCode di L187–188 dan L269–270. Gunakan identitas Frea sesuai ketentuan gateway.

**Uji penerimaan** — simulasi 401, 429, 500, timeout dan respons tanpa teks. Jumlah panggilan ke tujuan lain harus nol sebelum persetujuan. Tidak mengulang perintah yang sudah mengubah berkas ketika mencoba ulang.

### 2. Percakapan tampak tersambung tetapi konteks hilang

[agent.py L84–88](../src/agent.py#L84) membuat daftar pesan baru setiap run. [tui.py L524–546](../src/tui.py#L524) mengubah kartu atau history UI saja. Akibatnya /compact belum mengurangi konteks yang benar-benar dikirim. [agent.py L102–117](../src/agent.py#L102) mengembalikan kesalahan sebagai success=False, sementara [tui.py L618–624](../src/tui.py#L618) menyimpannya seperti jawaban.

**Perbaikan** — satu pemilik konteks per sesi. Untuk Frea, sertakan giliran sukses sebelumnya dalam batas token dan pertahankan pasangan panggilan alat serta hasilnya. Untuk agen eksternal, simpan ID sesi dan serahkan riwayat ke agen. Pisahkan /clear untuk layar, /new untuk konteks baru dan /compact untuk memangkas konteks. Jelaskan apa yang akan hilang. Sembunyikan /compact bila agen tidak mendukungnya.

**Uji penerimaan** — minta agen mengingat kata acak, tanyakan kembali, periksa payload kedua. Setelah /new kata tidak ikut. Setelah /clear tetap ikut. Kegagalan login tidak boleh muncul sebagai jawaban dalam payload berikutnya.

### 3. Persetujuan alat dan pembatalan belum terkoordinasi

[executor.py L557–565](../src/executor.py#L557) membaca input() sementara prompt_toolkit juga menguasai terminal. [tui.py L618](../src/tui.py#L618) menjalankan agen di thread. Ada risiko dua pembaca stdin bersaing. [executor.py L85–96](../src/executor.py#L85) mendaftarkan alat MCP dengan konfirmasi nonaktif, termasuk bila alat memiliki efek samping. [tui.py L409–424](../src/tui.py#L409) memblokir perintah saat sibuk. Ctrl+C menghapus draf atau keluar di L657–663. Keluar dari UI tidak menjamin operasi berhenti.

**Perbaikan** — gunakan satu dialog milik UI. Tampilkan agen, server, direktori, perintah atau diff, lalu pilihan Tolak dan Izinkan sekali. Default tolak untuk izin tak dikenal. Putus koneksi atau timeout membatalkan permintaan. Hindari meneruskan -y Frea ke agen lain. Ctrl+C saat sibuk meminta pembatalan, pertahankan draf dan tampilkan “Menghentikan…” sampai ada konfirmasi. Untuk thread lokal gunakan sinyal kooperatif, batas waktu I/O dan pengelolaan proses anak. Jangan mengandalkan pembatalan coroutine saja.

**Uji penerimaan** — tolak penulisan percobaan di direktori sementara, pastikan isi tetap. Ulangi ketika popup ditutup dan agen terputus. Uji pembatalan saat streaming, menunggu izin dan saat proses anak berjalan. Jangan menampilkan “Berhenti” jika pekerjaan masih berjalan.

## P1 • Alur harian

| Gejala dan bukti | Perubahan | Kriteria penerimaan |
|---|---|---|
| /status menunjukkan kilo bersamaan dengan openrouter/auto. [commands.py L17–19](../src/commands.py#L17) dan [main.py L41–56](../src/main.py#L41) menginisialisasi state terpisah | Ambil identitas dari koneksi aktif. Pisahkan agen, provider, model dan status autentikasi | Saat startup, setelah ganti model dan saat gagal, footer dan /status konsisten. Jangan mengaku terhubung berdasarkan nama model |
| /model memanggil fungsi sinkron di [tui.py L461](../src/tui.py#L461). [popup.py L939 dan L974](../src/popup.py#L939) berisi dua permintaan dengan timeout masing-masing 2,5 detik | Tampilkan cache atau model lokal dahulu. Muat katalog di latar, beri label kedaluwarsa, simpan pilihan saat daftar diperbarui | Dengan jaringan lambat popup tetap bisa dicari dan ditutup. Target respons input lokal di bawah 100 ms. Timeout bukan ukuran latensi aktual |
| Spinner lalu jawaban utuh di [tui.py L558–625](../src/tui.py#L558). Panggilan API di [providers.py L90](../src/providers.py#L90) belum streaming | Pisahkan menunggu, menulis, menjalankan alat, menunggu izin, gagal dan selesai. Gabungkan delta secara berkala. Pertahankan hasil parsial bila putus | Delta pertama muncul sebelum selesai. Hasil akhir tidak terduplikasi. Pengguna yang membaca bagian atas tidak dipaksa turun oleh hasil alat |
| Input satu baris di [tui.py L94 dan L694](../src/tui.py#L94). README menjanjikan multiline | Editor tumbuh sampai enam baris. Enter kirim, Esc lalu Enter untuk baris baru, paste blok sebagai satu draf. Simpan draf ketika popup dibuka | Tempel 50 baris tanpa mengirim otomatis. Coba emoji, teks lebar, baris panjang, resize dan pemulihan draf |
| Footer memakai dua panel setinggi satu baris di [tui.py L724–741](../src/tui.py#L724) | Di bawah 60 kolom tampilkan agen, status dan bantuan. Di bawah 100 singkat direktori. Gunakan lebar sel terminal | Pada 40×12, 80×24, 120×32 dan setelah resize tidak ada label setengah tampil. Status penting tetap terbaca tanpa warna |
| README berfokus pada Gemini dan config.ini, sedangkan [config.py](../src/config.py) memakai config.json | Perbarui contoh awal, cara masuk, lokasi konfigurasi, mode headless dan daftar tombol dari registri perintah bersama | Instalasi bersih bisa menemukan koneksi, membatalkan login dan membuka bantuan tanpa kredensial |

## Desain interaksi yang diusulkan

Contoh pada layar sempit ketika belum ada koneksi terverifikasi.

```text
frea  ~/frea              Belum terhubung

  Pilih cara bekerja
  > Codex         Masuk dengan ChatGPT
    Frea          Gunakan API key
    Gemini CLI    Hubungkan agen lokal

  Enter pilih   Esc kembali   ? bantuan
────────────────────────────────────────
❯ /connect
```

1. **/connect** memeriksa ketersediaan executable dan versi. Jelaskan proses yang akan dimulai, direktori kerja, akun yang digunakan dan sumber biaya. Jangan menjalankan perintah dari konfigurasi repo tanpa memperlihatkannya. Jika CLI tidak tersedia, tampilkan petunjuk pemasangan resmi.
2. **Login** menampilkan tindakan dari agen, waktu tunggu, batal dan coba lagi. Jika browser lokal tidak dapat menerima callback cloud, tawarkan kode perangkat bila tersedia. Jangan meminta cookie, kata sandi atau token ChatGPT lewat prompt. Rahasiakan URL login dan kode dari log serta riwayat.
3. **/agent** membuka sesi baru secara default ketika berganti agen. Pilihan “Kirim ringkasan” harus memperlihatkan isinya sebelum dikirim. Tampilkan siapa yang mengendalikan tools. Jangan menjalankan kembali tool yang sudah dieksekusi agen eksternal.
4. **/model** hanya berisi kemampuan agen aktif. **/status** menampilkan akun tersamarkan, workspace, izin, konektivitas dan kuota jika tersedia. Tampilkan “tidak tersedia” bila biaya tidak diketahui.
5. **/resume** membuka sesi sesuai agen, akun dan workspace. Saat berganti akun jangan tampilkan sesi lama. **/disconnect** melepaskan proses Frea. Pisahkan dari logout akun CLI bersama yang dapat memengaruhi aplikasi lain.

## Kontrak implementasi dan hasil riset

Pertahankan antarmuka provider untuk inferensi lokal. Tambahkan lapisan sesi di atas AgentLoop. Implementasi lokal membungkus AgentLoop, implementasi Codex dan ACP berkomunikasi dengan proses masing-masing. UI menerima peristiwa melalui antrean pada event loop. Kaitkan peristiwa dengan ID sesi, giliran dan permintaan agar balasan terlambat tidak mengubah sesi lain.

| Operasi | Codex app-server | ACP v1 |
|---|---|---|
| Mulai | codex app-server --listen stdio://, initialize lalu initialized | gemini --acp, initialize, periksa capabilities |
| Akun | account/read, account/login/start dengan chatgpt atau chatgptDeviceCode, account/login/completed, account/read ulang | authenticate bila diminta dengan metode yang ditawarkan agen |
| Sesi | thread/start atau thread/resume, turn/start | session/new, session/load bila didukung, session/prompt |
| Progres | item/agentMessage/delta, item/started, item/completed, turn/completed | session/update, hasil session/prompt |
| Izin | item/commandExecution/requestApproval, item/fileChange/requestApproval, item/permissions/requestApproval | session/request_permission, jawab dengan opsi yang diberikan |
| Batal | turn/interrupt atau account/login/cancel sesuai fase | session/cancel saat giliran aktif |

Gunakan transport lokal stdio dan batasi environment anak pada variabel yang diperlukan. Pisahkan stderr dari pesan protokol. Terapkan batas waktu handshake, validasi jenis pesan, tangani proses mati dan cegah duplikasi setelah reconnect. Jangan menyimpan kredensial di snapshot cloud. Versi Codex yang diuji bersifat alpha dan app-server ditandai eksperimental oleh CLI. Pin versi yang lolos pengujian kompatibilitas sebelum rilis. Jangan menganggap semua klien ACP mendukung resume, pemilihan model, sandbox atau izin yang sama.

### Urutan pengiriman

1. **Fondasi lokal** — tiga P0, status provider, tes dua giliran dan izin. Syarat lanjut berupa nol pengiriman lintas provider tanpa izin dan pembatalan yang dapat diverifikasi.
2. **TUI dan Codex** — mulai dengan simulasi JSON-RPC untuk login batal, akun kedaluwarsa, delta, izin dan reconnect. Lanjutkan uji akun nyata di workspace sementara dengan pengguna yang berhak. Verifikasi satu tugas baca, satu penolakan tulis dan satu resume. Ukur waktu dari /connect sampai jawaban pertama serta tahap tempat pengguna gagal.
3. **ACP dan Gemini** — uji negosiasi kemampuan, agen tanpa resume dan penolakan izin. Tambahkan agen lain setelah lolos tes kontrak yang sama. Tunda orkestrasi banyak agen sampai kepemilikan berkas dan konflik perubahan dapat dijelaskan di layar.

### Sumber yang dapat direproduksi

- [OpenAI Codex](https://github.com/openai/codex/tree/main/codex-rs/app-server) — bukti lokal dari `codex --version`, `codex app-server --help`, `codex app-server generate-json-schema --out <direktori-sementara>`, ClientRequest.json, ServerRequest.json, ServerNotification.json serta v2/LoginAccountResponse.json. Handshake lokal memverifikasi inisialisasi saja.
- [ACP SDK 2.16.1](https://www.npmjs.com/package/@agentclientprotocol/sdk/v/2.16.1) — periksa schema/v1/schema.json dari arsip npm. Jangan mencampur metode v2 tanpa negosiasi versi.
- [Gemini CLI 0.74.1](https://www.npmjs.com/package/@google/gemini-cli/v/0.74.1) — package/bundle/docs/cli/acp-mode.md mendokumentasikan gemini --acp dan JSON-RPC melalui stdio.
- Halaman web dokumentasi vendor mengembalikan HTTP 403 saat audit. Rujukan teknis di atas diperiksa melalui artefak distribusi. Harga, cakupan paket ChatGPT, kebijakan akun dan kompatibilitas versi produksi perlu diverifikasi kembali sebelum rilis.

## Micro-animation dan performa • prioritas sebelum streaming

**Temuan utama.** [Spinner](../src/tui.py#L577) meminta redraw setiap 80 ms selama agen aktif, termasuk ketika status tidak berubah. [Pembentukan transkrip](../src/tui.py#L263) menyusun header dan mengunjungi semua kartu. Terminal dapat menulis hanya sel yang berubah, tetapi kerja Python untuk menyiapkan tampilan tetap bertambah mengikuti riwayat.

### Pengukuran lokal

Waktu satu panggilan `OpenCodeTUI._get_transcript_tokens()` dalam milidetik. Gunakan satu instance baru per skenario dengan OpenCodeREPL tanpa agen. Tambahkan kartu assistant terbuka dengan judul Assistant dan isi 80 karakter per baris (`"abc " * 20`, gabung dengan newline). Satu pemanasan lalu 100 panggilan dengan perf_counter, ambil urutan ke-50 dan ke-95 setelah diurutkan.

| Kartu | Baris per kartu | p50 | p95 |
|---:|---:|---:|---:|
| 10 | 1 | 0,02 | 0,05 |
| 100 | 1 | 0,11 | 0,26 |
| 1.000 | 1 | 1,40 | 4,22 |
| 1.000 | 20 | 25,02 | 39,41 |

Pada skenario terberat, p95 mendekati separuh interval spinner. Ini pengukuran sintetis pembentukan fragmen teks saja. Layout, wrapping, penulisan terminal, latensi keyboard dan jaringan belum diukur. Jumlah permintaan redraw juga belum tentu sama dengan jumlah frame aktual.

### Aturan gerak yang diusulkan

| Interaksi | Respons visual | Kapan berhenti |
|---|---|---|
| Kirim prompt | Tampilkan kartu langsung. Setelah 200 ms tampilkan satu spinner 8 fps di lokasi tetap agar respons cepat tidak berkedip | Delta pertama, permintaan izin, gagal atau batal |
| Streaming | Gabungkan potongan teks per 50 ms. Jangan menahan teks untuk efek mengetik | Saat selesai, tampilkan sisa buffer segera |
| Alat aktif | Ganti label sesuai tahap dan tampilkan waktu berjalan per detik. Pakai satu indikator aktif untuk seluruh layar | Ganti dengan hasil eksplisit sukses, gagal atau dibatalkan |
| Izin dan login | Tampilkan fokus serta tindakan yang diperlukan secara statis. Hentikan spinner saat menunggu pengguna | Setelah pengguna memilih atau waktu habis |
| Navigasi dan lipat kartu | Ubah penanda ▸ menjadi ▾ seketika. Pertahankan posisi baris yang dibaca | Tanpa transisi tinggi atau scroll otomatis |
| Batal | Tampilkan “Menghentikan…” segera. Tetap izinkan navigasi | Setelah agen mengonfirmasi, tampilkan “Dihentikan” |

Sediakan pengaturan motion dengan pilihan normal, reduced dan off. Reduced memakai label statis dengan pembaruan saat tahap berubah. Off juga menghilangkan timer dekoratif. Mode pipe tidak mengirim frame animasi. Jangan mengandalkan warna atau karakter Braille sebagai satu-satunya informasi.

### Urutan optimasi dan pengujian

1. **Perbaiki makna status.** [on_result](../src/tui.py#L601) menandai kartu running terakhir dengan centang tanpa memeriksa sukses. Teruskan ID serta hasil terstruktur dari executor. Uji dua operasi selesai dalam urutan terbalik dan satu permintaan ditolak. Jangan menampilkan sukses palsu.
2. **Pisahkan indikator dari riwayat.** Simpan fragmen kartu stabil dan gunakan kembali saat spinner berubah. Batalkan cache pada perubahan isi, tema, hover, lebar atau status lipatan. Pisah panel saja belum menjamin prompt_toolkit melewati pemformatan transkrip. Ukur jumlah kartu yang diformat ulang per tick.
3. **Batasi kerja per frame.** Bila menyatukan fragmen masih mahal, gunakan UIControl dengan get_line yang mengambil baris terlihat dan indeks tinggi kartu. Hitung ulang wrapping setelah resize. Gunakan batas memori untuk cache. Jangan mengubah konteks model demi menghemat render.
4. **Satukan pembaruan di event loop.** Gabungkan delta dan timer, prioritaskan input, izin serta pembatalan. Saat pengguna menggulir ke atas, pertahankan posisi dan tampilkan jumlah pembaruan baru. Hentikan timer ketika tidak ada animasi terlihat.
5. **Target awal untuk pengujian berikutnya.** Pada 80×24 dengan 1.000 kartu × 20 baris, target p95 persiapan transkrip di bawah 10 ms saat hanya spinner berubah, p95 dari tombol sampai karakter tampil di bawah 50 ms, dan nol redraw akibat animasi selama 30 detik idle. Uji ulang pada 40×12, 120×32, resize, output alat panjang dan mode reduced. Bandingkan CPU, memori dan byte keluaran PTY pada beban identik. Target ini belum diverifikasi.
