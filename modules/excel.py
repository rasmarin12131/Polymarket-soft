from openpyxl.styles import Font, Alignment, Border, Side
from openpyxl.utils.cell import get_column_letter
from openpyxl import Workbook, load_workbook
from datetime import datetime
from time import sleep
import os

from modules.utils import logger
from modules.wallet import Wallet


class Excel:
    def __init__(self, total_len: int, name: str):
        if not os.path.isdir('results'): os.mkdir('results')
        self.name = name

        workbook = Workbook()
        sheet = workbook.active
        self.file_name = f'{name}_{total_len}accs_{datetime.now().strftime("%d_%m_%Y_%H_%M_%S")}.xlsx'

        for index, cell_params in enumerate([
            ["EVM privatekey", 15],
            ["EVM Address", 43],
            ["Polymarket Account", 45],
            ["Positions value", 16],
            ["Positions PNL", 13],
            ["Total positions", 13],
            ["Markets Traded", 13],
            ["Volume Traded", 13],
            ["Total Profit", 13],
            ["Claim Amount", 13],
            ["Polymarket Balance", 17],
            ["Wallet Balance", 13],
        ]):
            sheet.column_dimensions[get_column_letter(index+1)].width = cell_params[1]
            cell = sheet.cell(1, index+1)
            cell.value = cell_params[0]
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal='center')
            cell.border = Border(left=Side(style='thin'), bottom=Side(style='thin'), right=Side(style='thin'))

        workbook.save('results/'+self.file_name)

    def edit_table(self, wallet: Wallet, *params):
        while True:
            try:
                workbook = load_workbook('results/'+self.file_name)
                sheet = workbook.active

                sheet.append([
                    wallet.privatekey,
                    wallet.address,
                    *params,
                ])

                sheet.cell(sheet.max_row, 3).font = Font(color="0bbfff", underline="single")

                workbook.save('results/'+self.file_name)
                return True
            except PermissionError:
                logger.warning(f'Excel | Cant save excel file, close it!')
                sleep(3)
            except Exception as err:
                raise Exception(f'Cant save excel file: {err} | {wallet.address}')
