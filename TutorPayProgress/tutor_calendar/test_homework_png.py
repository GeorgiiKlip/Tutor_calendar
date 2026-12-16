import unittest
from io import BytesIO
from PIL import Image, ImageDraw
from . import homework_png as hw


def card(number, y=0):
    return dict(name=f"{number:02}.01.01 · тест.png", id=number, y=y, x=0)


class HomeworkTest(unittest.TestCase):
    def test_text_and_images(self):
        html = ("<div><strong>Задание 3.</strong> Найдите N.</div>"
                "<ul><li>N &lt; 10</li><li>N · 2</li></ul>"
                "<div>Ответ: 7</div><div>Задание 6. Найдите R.</div>")
        cards = [card(4, 20), dict(html=html, x=0, y=10),
                 dict(html="<div>Ответ: 5</div>", x=0, y=0)]
        tasks = list(hw.tasks(self, cards))
        self.assertEqual([n for n, _ in tasks], [3, 6, 4])
        expected = hw.render_text("Найдите N.\n• N < 10\n• N · 2")
        self.assertEqual(tasks[0][1].tobytes(), expected.tobytes())
        self.assertEqual(len(hw.pages(self, cards)), 1)

    def image(self, number):
        image = Image.new("RGB", (1000, 1000), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((50,40,60,55), fill="black")
        draw.rectangle((890,40,950,55), fill="gray")
        draw.line((50,70,950,70), fill="gray")
        draw.rectangle((50,90,810,990), fill=(number,0,0))
        draw.rectangle((910,90,950,110), fill="red")
        data = BytesIO()
        image.save(data, "PNG")
        return data.getvalue()

    def test_order_and_answers(self):
        pages = hw.pages(self, [card(i,i) for i in reversed(range(1,7))])
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0].pixelColor(40,90).red(), 1)
        self.assertEqual(pages[1].pixelColor(40,90).red(), 4)
        self.assertEqual(pages[0].pixelColor(900,90).name(), "#ffffff")
        for page in pages:
            self.assertEqual(page.height(), 3*(901+116))
            for y in range(0, page.height(), 901+116):
                self.assertEqual(page.pixelColor(12,y+90).name(), "#c4cbd3")
                self.assertEqual(page.pixelColor(12,y).name(), "#ffffff")

    def test_empty_and_unknown(self):
        for cards in ([], [dict(card(1),name="ответ.png")]):
            with self.assertRaises(ValueError):
                hw.pages(self, cards)
