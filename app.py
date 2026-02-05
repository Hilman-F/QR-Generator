import streamlit as st
import pandas as pd
import qrcode
from PIL import Image, ImageDraw, ImageFont
import io
import zipfile

# ================= KONFIGURASI HALAMAN =================
st.set_page_config(page_title="Ultimate QR Generator", layout="wide")

# ================= HELPER & LOGIC (Diadaptasi dari kode asli) =================
DPI = 300
CM_TO_INCH = 2.54

def col_letter_to_index(letter):
    if not letter: return 0
    return ord(letter.upper()) - ord("A")

def load_font(size, font_file=None, is_italic=False):
    # Jika user upload font
    if font_file is not None:
        try:
            return ImageFont.truetype(font_file, size)
        except:
            pass
    # Fallback ke default jika tidak ada font sistem/upload
    try:
        # Mencoba font standar server linux (Debian/Ubuntu)
        font_name = "LiberationSans-Italic.ttf" if is_italic else "LiberationSans-Regular.ttf"
        return ImageFont.truetype(font_name, size)
    except:
        return ImageFont.load_default()

def process_embedded_logo(uploaded_file, target_size, style, stroke_width=4):
    try:
        # Buka gambar dan pastikan mode RGBA (agar support transparansi)
        img = Image.open(uploaded_file).convert("RGBA")
    except:
        return Image.new("RGBA", (target_size, target_size), (0,0,0,0))

    # --- 1. RESIZE GAMBAR ---
    # Paksa gambar menjadi persegi sesuai target_size agar crop lingkaran sempurna
    img = img.resize((target_size, target_size), Image.LANCZOS)
    
    # Jika style 'none', kembalikan gambar resized apa adanya
    if style == "none":
        return img

    # --- 2. STYLE: SQUARE (KOTAK) ---
    elif style == "square":
        # Buat background putih (supaya QR code di belakangnya tertutup sempurna)
        bg = Image.new("RGBA", (target_size, target_size), (255, 255, 255, 255))
        # Tempel gambar di atas background putih
        bg.paste(img, (0, 0), img)
        return bg

    # --- 3. STYLE: CIRCLE (LINGKARAN) - BAGIAN YANG DIPERBAIKI ---
    elif style == "circle":
        # A. Buat gambar kosong transparan sebagai wadah akhir
        output = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
        
        # B. Buat Masking (Cetakan) Lingkaran
        # Kita buat ukuran 4x lipat lalu di-resize ke ukuran asli supaya pinggiran HALUS (Anti-aliasing)
        mask = Image.new("L", (target_size * 4, target_size * 4), 0)
        draw_mask = ImageDraw.Draw(mask)
        draw_mask.ellipse((0, 0, target_size * 4, target_size * 4), fill=255)
        mask = mask.resize((target_size, target_size), Image.LANCZOS)
        
        # C. Terapkan Masking
        # Tempel gambar 'img' ke 'output' HANYA pada area putih di 'mask'
        output.paste(img, (0, 0), mask)
        
        # D. Opsional: Tambahkan border putih tipis di lingkaran agar kontras dengan QR
        # (Jika tidak ingin border, hapus blok kode "border_circle" ini)
        border_circle = Image.new("RGBA", (target_size, target_size), (0,0,0,0))
        draw_border = ImageDraw.Draw(border_circle)
        # Gambar lingkaran putih di belakang sedikit
        # Agar logo tidak menyatu dengan dot hitam QR Code
        stroke_w = max(1, int(target_size * 0.05)) # 5% stroke
        
        # Buat background lingkaran putih dulu
        bg_white_circle = Image.new("RGBA", (target_size, target_size), (0,0,0,0))
        mask_bg = mask.copy()
        bg_white_circle.paste((255,255,255,255), (0,0), mask_bg)
        
        # Gabungkan: Putih di bawah, Gambar terpotong di atas
        final_circle = Image.alpha_composite(bg_white_circle, output)
        return final_circle

    # --- 4. STYLE: OUTLINE (KOTAK DENGAN BORDER PUTIH TEBAL) ---
    elif style == "outline":
        # Buat kanvas putih seukuran target
        bg = Image.new("RGBA", (target_size, target_size), (255, 255, 255, 255))
        
        # Hitung ukuran gambar dalam (dikurangi stroke)
        inner_size = target_size - (stroke_width * 2)
        if inner_size < 1: inner_size = 1
        
        # Resize gambar asli lebih kecil
        img_small = img.resize((inner_size, inner_size), Image.LANCZOS)
        
        # Tempel di tengah
        pos = (stroke_width, stroke_width)
        bg.paste(img_small, pos, img_small)
        return bg

    return img

def draw_text_with_spacing(draw, xy, text, font, fill, char_spacing, is_bold=False, is_underline=False):
    x, y = xy
    current_x = x
    stroke_w = 0
    if is_bold:
        try: stroke_w = max(1, int(font.size / 25))
        except: stroke_w = 1

    for char in text:
        draw.text((current_x, y), char, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=fill)
        char_w = draw.textlength(char, font=font) + stroke_w
        current_x += char_w + char_spacing
        
    if is_underline:
        final_w = current_x - x - char_spacing
        bbox = draw.textbbox((0,0), "M", font=font)
        line_y = y + bbox[3] + max(1, font.size // 10)
        line_thick = max(1, font.size // 20)
        draw.line([(x, line_y), (x + final_w, line_y)], fill=fill, width=line_thick)

def get_text_width_custom(draw, text, font, char_spacing, stroke_w=0):
    if not text: return 0
    total_w = 0
    for char in text:
        w = draw.textlength(char, font=font) + stroke_w 
        total_w += w + char_spacing
    return total_w - char_spacing if total_w > 0 else 0

# ================= CORE GENERATOR FUNCTION =================
def generate_image(params, data_row=None):
    # Unpack Params (agar kode lebih bersih)
    w_cm = params['w_cm']
    h_cm = params['h_cm']
    bg_col = params['bg_col']
    padding = params['padding']
    
    px_w = int((w_cm / CM_TO_INCH) * DPI)
    px_h = int((h_cm / CM_TO_INCH) * DPI)

    canvas = Image.new("RGB", (px_w, px_h), bg_col)
    draw = ImageDraw.Draw(canvas)

    # 1. DATA PREPARATION
    if params['mode'] == "Manual":
        url = params['url']
        txt_a, txt_b, txt_c = params['txt_a'], params['txt_b'], params['txt_c']
    else:
        # Excel logic
        def get_val(col_idx):
            try: 
                val = data_row.iloc[col_idx]
                return "" if pd.isna(val) else str(val).strip()
            except: return ""
            
        url = get_val(col_letter_to_index(params['col_url']))
        txt_a = get_val(col_letter_to_index(params['col_a']))
        txt_b = get_val(col_letter_to_index(params['col_b']))
        txt_c = get_val(col_letter_to_index(params['col_c']))
        
        # Override with custom text if provided in UI
        if params['custom_a']: txt_a = params['custom_a']
        if params['custom_b']: txt_b = params['custom_b']
        if params['custom_c']: txt_c = params['custom_c']

    # 2. QR CODE
    qr_size = 0
    if params['only_qr']:
        qr_size = min(px_w, px_h) - (padding * 2)
    else:
        if params['layout'] in ["Left", "Right"]:
            qr_size = px_h - (padding * 2)
        else:
            v_ratio = params['qr_v_ratio'] / 100.0
            qr_size = min(px_w, int(px_h * v_ratio)) - (padding * 2)
    
    if qr_size < 10: qr_size = 10

    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=0)
    qr.add_data(url)
    qr.make(fit=True)
    qr_raw = qr.make_image(fill_color=params['qr_col'], back_color=bg_col).convert("RGB")
    qr_img = qr_raw.resize((qr_size, qr_size), Image.LANCZOS)

    # Embed Logo di tengah QR
    if params['embed_qr_logo'] and params['logo_file']:
        scale_pct = params['qr_logo_scale'] / 100.0
        l_sz = int(qr_size * scale_pct)
        l_final = process_embedded_logo(params['logo_file'], l_sz, params['qr_logo_style'], params['qr_logo_stroke'])
        pos = ((qr_size - l_final.width)//2, (qr_size - l_final.height)//2)
        qr_img.paste(l_final, pos, l_final)

    # 3. POSITIONING
    qr_x, qr_y = 0, 0
    info_x, info_y, info_w, info_h = 0, 0, 0, 0
    gap = params['gap_qr_content']

    if params['only_qr']:
        qr_x = (px_w - qr_img.width) // 2
        qr_y = (px_h - qr_img.height) // 2
        canvas.paste(qr_img, (qr_x, qr_y))
        return canvas, f"{txt_a}_{txt_b}"

    # Layout logic
    layout = params['layout']
    if layout == "Left": 
        info_w = px_w - qr_size - (padding * 2) - gap
        info_h = px_h - (padding * 2)
        info_x = padding
        info_y = padding
        qr_x = info_x + info_w + gap
        qr_y = (px_h - qr_img.height) // 2
    elif layout == "Right":
        qr_x = padding
        qr_y = (px_h - qr_img.height) // 2
        info_x = qr_x + qr_img.width + gap
        info_w = px_w - info_x - padding
        info_h = px_h - (padding * 2)
        info_y = padding
    elif layout == "Top":
        info_w = px_w - (padding * 2)
        info_h = px_h - qr_size - (padding * 2) - gap
        info_x = padding
        info_y = padding
        qr_x = (px_w - qr_img.width) // 2
        qr_y = info_y + info_h + gap
    elif layout == "Bottom":
        qr_x = (px_w - qr_img.width) // 2
        qr_y = padding
        info_x = padding
        info_y = qr_y + qr_img.height + gap
        info_w = px_w - (padding * 2)
        info_h = px_h - info_y - padding

    canvas.paste(qr_img, (qr_x, qr_y))

    # 4. INFO BOX DRAWING
    if info_w < 10 or info_h < 10: return canvas, "error"

    split_ratio = params['split_ratio']
    h_logo_box = int(info_h * (split_ratio / 10.0))
    h_text_box = info_h - h_logo_box
    
    box_logo_y = info_y
    box_text_y = info_y + h_logo_box

    # Draw Header Logo
    if params['logo_enabled'] and params['logo_file'] and h_logo_box > 0:
        try:
            raw_logo = Image.open(params['logo_file']).convert("RGBA")
            user_scale = params['logo_header_scale'] / 100.0
            base_h = h_logo_box * 0.8
            target_h = int(base_h * user_scale)
            ratio = raw_logo.width / raw_logo.height
            target_w = int(target_h * ratio)
            
            if target_w > info_w:
                target_w = info_w
                target_h = int(target_w / ratio)
            
            if target_w > 0 and target_h > 0:
                l_final = raw_logo.resize((target_w, target_h), Image.LANCZOS)
                
                ah = params['align_logo_h']
                if ah == "Center": lx = info_x + (info_w - target_w) // 2
                elif ah == "Right": lx = info_x + (info_w - target_w)
                else: lx = info_x
                
                av = params['align_logo_v']
                if av == "Middle": ly = box_logo_y + (h_logo_box - target_h) // 2
                elif av == "Bottom": ly = box_logo_y + (h_logo_box - target_h)
                else: ly = box_logo_y
                
                canvas.paste(l_final, (lx, ly), l_final)
        except: pass

    # Draw Text
    if h_text_box > 0:
        valid_items = []
        def build(txt, p_key, gap_next):
            if not txt: return None
            return {
                'txt': txt,
                'font': load_font(params[f'size_{p_key}'], params['font_file'], params[f'style_{p_key}_i']),
                'col': params[f'col_{p_key}'],
                'gap': gap_next,
                'bold': params[f'style_{p_key}_b'],
                'under': params[f'style_{p_key}_u'],
                'space': params[f'space_{p_key}']
            }
        
        item_a = build(txt_a, 'a', params['gap_a_b'])
        item_b = build(txt_b, 'b', params['gap_b_c'])
        item_c = build(txt_c, 'c', 0)

        if item_a: valid_items.append(item_a)
        if item_b: valid_items.append(item_b)
        if item_c: valid_items.append(item_c)

        if valid_items:
            dummy_draw = ImageDraw.Draw(Image.new("RGB", (1,1)))
            total_h = 0
            for item in valid_items:
                stroke_pad = int(item['font'].size / 25) if item['bold'] else 0
                w = get_text_width_custom(dummy_draw, item['txt'], item['font'], item['space'], stroke_pad)
                bbox = dummy_draw.textbbox((0,0), str(item['txt']), font=item['font'], stroke_width=stroke_pad)
                h = bbox[3] - bbox[1]
                item['w'] = w
                item['h'] = h
                total_h += h + item['gap']
            
            total_h -= valid_items[-1]['gap'] # Remove last gap

            avt = params['align_v']
            if avt == "Middle": cur_y = box_text_y + (h_text_box - total_h) // 2
            elif avt == "Bottom": cur_y = box_text_y + (h_text_box - total_h)
            else: cur_y = box_text_y 

            aht = params['align_h']
            for item in valid_items:
                if aht == "Center": txt_x = info_x + (info_w - item['w']) // 2
                elif aht == "Right": txt_x = info_x + (info_w - item['w'])
                else: txt_x = info_x
                
                draw_text_with_spacing(draw, (txt_x, cur_y), item['txt'], item['font'], item['col'], item['space'], item['bold'], item['under'])
                cur_y += item['h'] + item['gap']

    return canvas, f"{txt_a}_{txt_b}".strip("_")

# ================= UI STREAMLIT =================

# --- SIDEBAR CONFIG ---
with st.sidebar:
    st.header("⚙️ Konfigurasi")
    
    with st.expander("1. Canvas & Layout", expanded=True):
        col1, col2 = st.columns(2)
        w_cm = col1.number_input("Lebar (cm)", 1, 100, 12)
        h_cm = col2.number_input("Tinggi (cm)", 1, 100, 5)
        bg_col = st.color_picker("Background", "#FFFFFF")
        layout = st.selectbox("Posisi Box Info", ["Left", "Right", "Top", "Bottom"], index=2)
        only_qr = st.checkbox("Hanya QR Code")
        split_ratio = st.slider("Rasio Logo:Text (0-10)", 0.0, 10.0, 4.0)
        padding = st.number_input("Padding Canvas", 0, 100, 40)
        qr_v_ratio = st.slider("Rasio Tinggi QR (Vertikal)", 10, 90, 60)

    with st.expander("2. Gambar & Logo"):
        uploaded_logo = st.file_uploader("Upload Logo", type=['png', 'jpg'])
        logo_enabled = st.checkbox("Tampilkan Logo Header", True)
        logo_header_scale = st.slider("Skala Logo Header", 10, 150, 80)
        st.divider()
        embed_qr_logo = st.checkbox("Embed Logo di Tengah QR")
        qr_logo_scale = st.slider("Skala Logo QR", 5, 40, 25)
        qr_logo_style = st.selectbox("Style Logo QR", ["none", "square", "circle", "outline"], index=1)
        qr_logo_stroke = st.number_input("Tebal Stroke Logo QR", 0, 20, 5)

    with st.expander("3. Text Styles"):
        uploaded_font = st.file_uploader("Custom Font (.ttf)", type=['ttf'])
        
        def text_style_ui(label, key):
            st.markdown(f"**{label}**")
            c1, c2 = st.columns(2)
            sz = c1.number_input(f"Size {key}", 5, 300, 40, key=f"s_{key}")
            col = c2.color_picker(f"Warna {key}", "#000000", key=f"c_{key}")
            sp = st.number_input(f"Spasi Karakter {key}", -20, 100, 0, key=f"sp_{key}")
            
            c3, c4, c5 = st.columns(3)
            b = c3.checkbox("B", key=f"b_{key}")
            i = c4.checkbox("I", key=f"i_{key}")
            u = c5.checkbox("U", key=f"u_{key}")
            return sz, col, sp, b, i, u

        sz_a, c_a, sp_a, b_a, i_a, u_a = text_style_ui("Header A", "a")
        gap_a_b = st.number_input("Jarak A ke B", 0, 200, 20)
        sz_b, c_b, sp_b, b_b, i_b, u_b = text_style_ui("Header B", "b")
        gap_b_c = st.number_input("Jarak B ke C", 0, 200, 20)
        sz_c, c_c, sp_c, b_c, i_c, u_c = text_style_ui("Header C", "c")
        
        st.markdown("**Alignment**")
        align_h = st.selectbox("Align Text H", ["Left", "Center", "Right"])
        align_v = st.selectbox("Align Text V", ["Top", "Middle", "Bottom"], index=1)
        align_logo_h = st.selectbox("Align Logo H", ["Left", "Center", "Right"])
        align_logo_v = st.selectbox("Align Logo V", ["Top", "Middle", "Bottom"], index=1)

    with st.expander("4. QR Settings"):
        qr_col = st.color_picker("Warna QR", "#000000")
        gap_qr_content = st.number_input("Jarak QR ke Info", 0, 200, 50)

# ================= MAIN AREA =================
st.title("📱 Ultimate QR Generator (Web)")

mode = st.radio("Mode Input", ["Manual", "Excel Batch"], horizontal=True)

# Kumpulkan semua parameter dalam dictionary
params = {
    'w_cm': w_cm, 'h_cm': h_cm, 'bg_col': bg_col, 'layout': layout,
    'only_qr': only_qr, 'split_ratio': split_ratio, 'padding': padding,
    'qr_v_ratio': qr_v_ratio, 'logo_file': uploaded_logo,
    'logo_enabled': logo_enabled, 'logo_header_scale': logo_header_scale,
    'embed_qr_logo': embed_qr_logo, 'qr_logo_scale': qr_logo_scale,
    'qr_logo_style': qr_logo_style, 'qr_logo_stroke': qr_logo_stroke,
    'font_file': uploaded_font,
    'size_a': sz_a, 'col_a': c_a, 'space_a': sp_a, 'style_a_b': b_a, 'style_a_i': i_a, 'style_a_u': u_a,
    'gap_a_b': gap_a_b,
    'size_b': sz_b, 'col_b': c_b, 'space_b': sp_b, 'style_b_b': b_b, 'style_b_i': i_b, 'style_b_u': u_b,
    'gap_b_c': gap_b_c,
    'size_c': sz_c, 'col_c': c_c, 'space_c': sp_c, 'style_c_b': b_c, 'style_c_i': i_c, 'style_c_u': u_c,
    'align_h': align_h, 'align_v': align_v, 'align_logo_h': align_logo_h, 'align_logo_v': align_logo_v,
    'qr_col': qr_col, 'gap_qr_content': gap_qr_content,
    'mode': mode
}

if mode == "Manual":
    c1, c2 = st.columns([3, 1])
    with c1:
        params['url'] = st.text_input("URL / Data QR", "https://example.com")
        params['txt_a'] = st.text_input("Teks Header A", "JUDUL UTAMA")
        params['txt_b'] = st.text_input("Teks Header B", "Sub Judul / Info")
        params['txt_c'] = st.text_input("Teks Header C", "Detail Tambahan")
    
    with c2:
        st.info("Preview akan muncul otomatis di bawah")
    
    if st.button("Generate Preview"):
        img, _ = generate_image(params)
        st.image(img, caption="Preview Hasil", use_column_width=False)
        
        # Download Button
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=95, dpi=(DPI, DPI))
        byte_im = buf.getvalue()
        st.download_button(
            label="Download Gambar",
            data=byte_im,
            file_name="QR_Manual.jpg",
            mime="image/jpeg"
        )

else: # Mode Excel
    uploaded_excel = st.file_uploader("Upload File Excel (.xlsx)", type=['xlsx'])
    
    c_col1, c_col2, c_col3, c_col4 = st.columns(4)
    params['col_url'] = c_col1.text_input("Kolom URL", "D")
    params['col_a'] = c_col2.text_input("Kolom A", "A")
    params['col_b'] = c_col3.text_input("Kolom B", "B")
    params['col_c'] = c_col4.text_input("Kolom C", "C")

    st.caption("Optional: Isi di bawah untuk override (menimpa) data Excel")
    col_cust1, col_cust2, col_cust3 = st.columns(3)
    params['custom_a'] = col_cust1.text_input("Custom A (Override)")
    params['custom_b'] = col_cust2.text_input("Custom B (Override)")
    params['custom_c'] = col_cust3.text_input("Custom C (Override)")

    if uploaded_excel:
        df = pd.read_excel(uploaded_excel)
        st.write(f"Data ditemukan: {len(df)} baris")
        
        if st.button("Generate Preview (Baris Pertama)"):
            img, _ = generate_image(params, df.iloc[0])
            st.image(img, caption="Preview Baris 1")

        if st.button(f"Generate ALL ({len(df)} Files) & ZIP"):
            progress_bar = st.progress(0)
            zip_buffer = io.BytesIO()
            
            with zipfile.ZipFile(zip_buffer, "w") as zip_file:
                for i, row in df.iterrows():
                    try:
                        img, fname = generate_image(params, row)
                        img_byte_arr = io.BytesIO()
                        img.save(img_byte_arr, format='JPEG', quality=95, dpi=(DPI, DPI))
                        
                        clean_name = "".join([c for c in fname if c.isalnum() or c in (' ', '_', '-')]).strip()
                        if not clean_name: clean_name = f"QR_{i}"
                        
                        zip_file.writestr(f"{clean_name}.jpg", img_byte_arr.getvalue())
                    except Exception as e:
                        st.error(f"Error baris {i}: {e}")
                    
                    progress_bar.progress((i + 1) / len(df))
            
            st.success("Selesai! Silakan download file ZIP di bawah.")
            st.download_button(
                label="Download ZIP",
                data=zip_buffer.getvalue(),
                file_name="QR_Batch_Output.zip",
                mime="application/zip"
            )
