"""Расчёт задач о посимвольном кодировании. Ключ КЕГЭ в расчёте не используется."""
import re
from fractions import Fraction


def solve(condition):
    s = ' '.join(condition.lower().split())
    nums = [Fraction(x.replace(' ', '').replace(',', '.'))
            for x in re.findall(r'\d+(?: \d{3}\b)*(?:,\d+)?', s)]
    nums = [int(x) if x.denominator == 1 else x for x in nums]
    unit = next((u for name, u in [('гбайт', 2**30), ('мбайт', 2**20),
                                    ('кбайт', 1024), ('килобайт', 1024)] if name in s), 1)
    steps = []

    def bits(size):
        b = (size-1).bit_length()
        steps.append(f'Для {size} вариантов нужно {b} бит, так как 2^{b-1} < {size} ≤ 2^{b}.')
        return b

    def record(length, alphabet, extra=0):
        b = bits(alphabet)
        size = (length*b + 7)//8
        steps.append(f'На код нужно ⌈{length} × {b} / 8⌉ = {size} байт.')
        if extra:
            steps.append(f'С учётом дополнительных данных получается {size} + {extra} = {size+extra} байт.')
        return size + extra

    def result(expr, answer):
        steps.append(f'{expr} = {answer}.')
        return str(answer), '\n'.join(f'{i}. {step}' for i, step in enumerate(steps, 1))

    def capacity(volume, count):
        total = int(volume*unit)
        size = total//count
        steps.append(f'На одну запись приходится ⌊{total} / {count}⌋ = {size} байт.')
        return size

    if 'паролей' in s and 'двух типов' in s:
        x, y, a, b, v = nums
        total = v*unit
        choices = [i for i in range(1, 65) if a*((x*i+7)//8)+b*((y*i+7)//8)==total]
        steps.append(f'Перебираем биты i для одного символа. Каждый пароль округляем до байт отдельно. '
                     f'{a} × ⌈{x}i/8⌉ + {b} × ⌈{y}i/8⌉ = {total}. Подходят i ∈ {choices}.')
        if 'максимально' in s:
            return result(f'Максимальный алфавит 2^{max(choices)}', 2**max(choices))
        return result(f'Минимальный алфавит 2^{min(choices)-1} + 1', 2**(min(choices)-1)+1)
    if 'код и индекс вместе' in s:
        alphabet, count, v = nums
        b, index = bits(alphabet), bits(count)
        size = capacity(v, count)
        steps.append(f'Длина L должна удовлетворять {8*(size-1)} < {b}L + {index} ≤ {8*size}.')
        if 'минимально возможную длину' in s:
            return result(f'⌊({8*(size-1)} − {index}) / {b}⌋ + 1', (8*(size-1)-index)//b+1)
        return result(f'⌊({8*size} − {index}) / {b}⌋', (8*size-index)//b)
    if 'номер подразделения' in s:
        length, lo, hi, first, last, extra = nums
        size = record(length, 52+hi-lo+1)
        department = record(1, last-first+1)
        return result(f'{size} + {department} + {extra}', size+department+extra)
    if 'простых элементов' in s:
        length, count, types, records, v = nums
        size = capacity(v, records)
        b, c = bits(26), bits(types)
        return result(f'{size} − ⌈({length} × {b} + {count} × {c}) / 8⌉',
                      size-(length*b+count*c+7)//8)
    if 'тип блока' in s:
        length, low, high, count, v = nums
        b, c = bits(52), bits(high-low+1)
        size = (length*b+c+7)//8
        steps.append(f'Блок занимает ⌈({length} × {b} + {c}) / 8⌉ = {size} байт.')
        return result(f'⌊{v*unit} / ({count} × {size})⌋', v*unit//(count*size))
    if 'номером дня в году' in s:
        length, count, v = nums
        size = capacity(v, count)
        b, day = bits(26), bits(365)
        return result(f'{size} − ⌈({length} × {b} + {day}) / 8⌉', size-(length*b+day+7)//8)
    if 'электронная метка' in s:
        length, letters, digits, v = nums
        size = record(length, letters+digits)
        return result(f'{v} − {size}', v-size)
    if 'дополнительных сведений об одной детали' in s:
        length, special, count, v = nums
        size, code = capacity(v, count), record(length, 62+special)
        return result(f'{size} − {code}', size-code)
    if 'количестве пользователей' in s or 'количество читателей' in s or 'количество номеров деталей' in s:
        if 'количество читателей' in s:
            length, extra, v = nums
            size = record(length, 36, extra)
        elif 'количество номеров деталей' in s:
            length, special, v = nums
            size = record(length, 36+special)
        else:
            length, special, extra, v = nums
            size = record(length, 62+special, extra)
        return result(f'⌊{v*unit} / {size}⌋', v*unit//size)
    bound = re.search(r'(не более|не менее|более|менее)\s+\d', s)
    if not bound:
        length, special, count = nums
        digits = 17 if 'семнадцатеричной' in s else 10
        steps.append(f'Алфавит содержит {digits} + {special} = {digits+special} символов.')
        size = record(length, digits+special)
        return result(f'{count} × {size} / {unit}', count*size//unit)
    *params, count, volume = nums
    total = int(volume*unit)
    op = bound[1]
    lower = op in ('более', 'не менее')
    size = {'более': total//count+1, 'не менее': (total+count-1)//count,
            'менее': (total-1)//count, 'не более': total//count}[op]
    steps.append(f'Условие «{op} {total} байт» на {count} записей означает, что одна запись '
                 f'занимает {"не менее" if lower else "не более"} {size} байт.')
    threshold = 8*(size-1) if lower else 8*size
    steps.append(f'До округления длина кода в битах должна быть {">" if lower else "≤"} {threshold}.')
    if 'мощность алфавита' in s or 'технический набор' in s:
        length, = params
        b = threshold//length + int(lower)
        if not 1 <= b <= 128:
            raise ValueError('Необычный размер символа')
        steps.append(f'На символ требуется {"минимум" if lower else "максимум"} '
                     f'⌊{threshold} / {length}⌋{" + 1" if lower else ""} = {b} бит.')
        if 'технический набор' in s:
            return result(f'Вычитаем оба регистра русских букв: 2^{b} − 2 × 33', 2**b-66)
        if 'не может' in s:
            return result(f'Наибольший неподходящий алфавит 2^{b-1}', 2**(b-1))
        if lower:
            return result(f'Минимальный алфавит 2^{b-1} + 1', 2**(b-1)+1)
        return result(f'Максимальный алфавит 2^{b}', 2**b)
    if 'длин' not in s or 'цифр' not in s:
        raise ValueError('Неизвестный тип задачи')
    if params[:2] == [0, 9]:
        params = params[2:]
    steps.append('Мощность алфавита равна ' + ' + '.join(map(str, [10, *params])) + '.')
    b = bits(10+sum(params))
    return result(f'⌊{threshold} / {b}⌋' + (' + 1' if lower else ''), threshold//b+int(lower))

