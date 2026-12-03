from docx import Document
import os

os.makedirs('data/raw/docx', exist_ok=True)
doc = Document()
doc.add_heading('সোনালী ব্যাংক অ্যাকাউন্টের মাধ্যমে পেমেন্ট প্রক্রিয়া', 1)
doc.add_paragraph('ধাপ ১: পেমেন্ট বিবরণী দেখা - ইউজার লগইন করে পেমেন্ট বিবরণী দেখবে।')
doc.add_paragraph('ধাপ ২: নিশ্চিতকরণ - ইউজার নিশ্চিত করবে।')
doc.add_paragraph('ধাপ ৩: পেমেন্ট সম্পন্ন - ইউজার পেমেন্ট করবে।')

doc.add_heading('বিদেশি অনুদানের হিসাব', 1)
doc.add_paragraph('ধাপ ১: অন্য হিসাব - এটা অন্য ধাপ ১।')
doc.add_paragraph('ধাপ ২: অন্য হিসাব - এটা অন্য ধাপ ২।')
doc.add_paragraph('ধাপ ৪ এবং ধাপ ৫: অন্য হিসাবের কাজ।')

doc.save('data/raw/docx/payment_test.docx')
print('Created test docx file.')
