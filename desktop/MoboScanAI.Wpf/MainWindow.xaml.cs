
using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.Data;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace MoboScanAI.Wpf;

public partial class MainWindow : Window
{
    // =============================================
    // HTTP
    // =============================================

    private static readonly HttpClient Http = new()
    {
        BaseAddress = new Uri("http://127.0.0.1:8765/"),
        Timeout = TimeSpan.FromMinutes(10)
    };

    // =============================================
    // State
    // =============================================

    private string? _selectedPath;

    private DataTable? _recognizedTable;

    private JsonElement? _documentResult;

    private JsonElement? _tableResult;

    private bool _hasRecognizedResult;

    // =============================================
    // Constructor
    // =============================================

    public MainWindow()
    {
        InitializeComponent();

        Loaded += async (_, _) => await CheckEngineAsync();
    }

    // =============================================
    // Select image
    // =============================================

    private void SelectImage_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFileDialog
        {
            Title = "انتخاب تصویر فاکتور",

            Filter =
                "تصاویر|*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.bmp"
        };

        if (dialog.ShowDialog() != true)
            return;

        _selectedPath = dialog.FileName;

        SelectedFile.Text = _selectedPath;

        Preview.Source = LoadBitmap(_selectedPath);

        // Reset previous results
        _recognizedTable = null;
        _documentResult = null;
        _tableResult = null;
        _hasRecognizedResult = false;

        TableGrid.ItemsSource = null;

        ExtractedTextBox.Clear();

        ExportExcelButton.IsEnabled = false;

        TableSummary.Text = "هنوز جدولی استخراج نشده";

        DocumentSummary.Text = "هنوز متنی استخراج نشده";

        StatusText.Text = "تصویر با موفقیت بارگذاری شد.";
    }

    // =============================================
    // Engine status
    // =============================================

    private async void CheckEngine_Click(
        object sender,
        RoutedEventArgs e)
    {
        await CheckEngineAsync();
    }

    private async Task CheckEngineAsync()
    {
        try
        {
            using var response = await Http.GetAsync("health");

            await EnsureSuccessAsync(response);

            EngineStatus.Text = "موتور: متصل";

            EngineStatus.Foreground = Brushes.LightGreen;

            StatusText.Text = "ارتباط با موتور Python برقرار است.";
        }
        catch (Exception ex)
        {
            EngineStatus.Text = "موتور: قطع";

            EngineStatus.Foreground = Brushes.OrangeRed;

            StatusText.Text =
                "سرویس Python را اجرا کنید. " + ex.Message;
        }
    }

    // =============================================
    // Image preprocessing
    // =============================================

    private async void Preprocess_Click(
        object sender,
        RoutedEventArgs e)
    {
        if (!EnsureImageSelected())
            return;

        try
        {
            StatusText.Text = "در حال پیش‌پردازش تصویر...";

            using var form = CreateImageForm(_selectedPath!);

            using var response = await Http.PostAsync(
                "api/preprocess",
                form
            );

            await EnsureSuccessAsync(response);

            byte[] bytes =
                await response.Content.ReadAsByteArrayAsync();

            string outputPath = Path.Combine(
                Environment.GetFolderPath(
                    Environment.SpecialFolder.MyPictures
                ),
                "MoboScanAI-processed.png"
            );

            await File.WriteAllBytesAsync(outputPath, bytes);

            Preview.Source = LoadBitmap(outputPath);

            StatusText.Text =
                "پیش‌پردازش انجام شد: " + outputPath;
        }
        catch (Exception ex)
        {
            StatusText.Text =
                "خطا در پیش‌پردازش: " + ex.Message;

            MessageBox.Show(
                ex.Message,
                "خطای پیش‌پردازش",
                MessageBoxButton.OK,
                MessageBoxImage.Error
            );
        }
    }

    // =============================================
    // Combined recognition: Text + Table
    // =============================================

    private async void RecognizeAll_Click(
        object sender,
        RoutedEventArgs e)
    {
        if (!EnsureImageSelected())
            return;

        try
        {
            RecognizeAllButton.IsEnabled = false;

            ExportExcelButton.IsEnabled = false;

            _hasRecognizedResult = false;

            _documentResult = null;
            _tableResult = null;
            _recognizedTable = null;

            ExtractedTextBox.Clear();

            TableGrid.ItemsSource = null;

            TableSummary.Text = "در حال استخراج جدول...";

            DocumentSummary.Text = "در حال استخراج متن...";

            StatusText.Text =
                "در حال استخراج هم‌زمان متن و جدول؛ لطفاً صبر کنید...";

            using var form = CreateImageForm(_selectedPath!);

            // New combined API
            using var response = await Http.PostAsync(
                "api/recognize-all",
                form
            );

            await EnsureSuccessAsync(response);

            await using var stream =
                await response.Content.ReadAsStreamAsync();

            using var json =
                await JsonDocument.ParseAsync(stream);

            JsonElement root = json.RootElement;

            // =====================================
            // Document result
            // =====================================

            if (root.TryGetProperty(
                    "document",
                    out JsonElement documentElement)
                &&
                documentElement.ValueKind == JsonValueKind.Object)
            {
                _documentResult = documentElement.Clone();

                string extractedText =
                    GetString(documentElement, "extracted_text");

                ExtractedTextBox.Text = extractedText;

                string documentType =
                    GetString(documentElement, "document_type");

                string reviewStatus =
                    GetString(documentElement, "review_status");

                DocumentSummary.Text =
                    $"نوع سند: {Fallback(documentType, "نامشخص")}\n" +
                    $"وضعیت: {Fallback(reviewStatus, "نیازمند بازبینی")}\n" +
                    $"تعداد کاراکتر: {extractedText.Length}";
            }
            else
            {
                DocumentSummary.Text =
                    "متنی از سند استخراج نشد.";
            }

            // =====================================
            // Table result
            // =====================================

            if (root.TryGetProperty(
                    "table",
                    out JsonElement tableElement)
                &&
                tableElement.ValueKind == JsonValueKind.Object)
            {
                _tableResult = tableElement.Clone();

                DisplayTableResult(tableElement);
            }
            else
            {
                TableSummary.Text =
                    "جدولی در تصویر شناسایی نشد.";

                _recognizedTable = null;
            }

            // =====================================
            // Errors returned by API
            // =====================================

            string errorMessage = "";

            if (root.TryGetProperty(
                    "errors",
                    out JsonElement errorsElement)
                &&
                errorsElement.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement error in errorsElement.EnumerateArray())
                {
                    string module = GetString(error, "module");

                    string message = GetString(error, "message");

                    if (!string.IsNullOrWhiteSpace(message))
                    {
                        errorMessage +=
                            $"{module}: {message}\n";
                    }
                }
            }

            // =====================================
            // Final state
            // =====================================

            bool hasDocument = _documentResult.HasValue;

            bool hasTable = _tableResult.HasValue;

            _hasRecognizedResult = hasDocument || hasTable;

            ExportExcelButton.IsEnabled = _hasRecognizedResult;

            if (!_hasRecognizedResult)
            {
                StatusText.Text =
                    "استخراج متن و جدول ناموفق بود.";

                MessageBox.Show(
                    string.IsNullOrWhiteSpace(errorMessage)
                        ? "هیچ نتیجه‌ای از موتور دریافت نشد."
                        : errorMessage,
                    "خطای استخراج",
                    MessageBoxButton.OK,
                    MessageBoxImage.Warning
                );

                return;
            }

            if (!string.IsNullOrWhiteSpace(errorMessage))
            {
                StatusText.Text =
                    "بخشی از پردازش انجام نشد. نتایج موفق قابل استفاده هستند.";

                MessageBox.Show(
                    errorMessage,
                    "گزارش پردازش",
                    MessageBoxButton.OK,
                    MessageBoxImage.Warning
                );
            }
            else
            {
                StatusText.Text =
                    "استخراج متن و جدول با موفقیت انجام شد. " +
                    "نتایج را بررسی و در صورت نیاز ویرایش کنید.";
            }
        }
        catch (Exception ex)
        {
            StatusText.Text =
                "خطا در استخراج: " + ex.Message;

            TableSummary.Text = "استخراج جدول ناموفق بود.";

            DocumentSummary.Text = "استخراج متن ناموفق بود.";

            MessageBox.Show(
                ex.Message,
                "خطای استخراج متن و جدول",
                MessageBoxButton.OK,
                MessageBoxImage.Error
            );
        }
        finally
        {
            RecognizeAllButton.IsEnabled = true;

            ExportExcelButton.IsEnabled =
                _hasRecognizedResult;
        }
    }

    // =============================================
    // Display table
    // =============================================

    private void DisplayTableResult(JsonElement root)
    {
        if (!root.TryGetProperty(
                "tables",
                out JsonElement tablesElement)
            ||
            tablesElement.ValueKind != JsonValueKind.Array
            ||
            tablesElement.GetArrayLength() == 0)
        {
            _recognizedTable = null;

            TableGrid.ItemsSource = null;

            TableSummary.Text =
                "جدولی در تصویر شناسایی نشد.";

            return;
        }

        _recognizedTable = BuildDataTable(tablesElement);

        TableGrid.ItemsSource =
            _recognizedTable.DefaultView;

        int tableCount =
            tablesElement.GetArrayLength();

        int rowCount =
            _recognizedTable.Rows.Count;

        // Two metadata columns + review column
        int dataColumnCount = Math.Max(
            0,
            _recognizedTable.Columns.Count - 3
        );

        int reviewCount = 0;

        if (root.TryGetProperty(
                "summary",
                out JsonElement summary)
            &&
            summary.TryGetProperty(
                "cells_needing_review",
                out JsonElement reviewElement)
            &&
            reviewElement.TryGetInt32(out int parsedReviewCount))
        {
            reviewCount = parsedReviewCount;
        }

        TableSummary.Text =
            $"تعداد جدول: {tableCount}\n" +
            $"تعداد ردیف: {rowCount}\n" +
            $"تعداد ستون: {dataColumnCount}\n" +
            $"سلول‌های نیازمند بازبینی: {reviewCount}";
    }

    // =============================================
    // Build DataTable from JSON
    // =============================================

    private static DataTable BuildDataTable(
        JsonElement tablesElement)
    {
        var parsedRows =
            new List<(
                int TableNo,
                string RowType,
                Dictionary<int, string> Cells,
                bool Review
            )>();

        int maxColumns = 0;

        int tableNo = 0;

        foreach (JsonElement table in tablesElement.EnumerateArray())
        {
            tableNo++;

            if (!table.TryGetProperty(
                    "rows",
                    out JsonElement rowsElement)
                ||
                rowsElement.ValueKind != JsonValueKind.Array)
            {
                continue;
            }

            foreach (JsonElement row in rowsElement.EnumerateArray())
            {
                string rowType = GetString(row, "row_type");

                var cells = new Dictionary<int, string>();

                bool review = false;

                if (row.TryGetProperty(
                        "cells",
                        out JsonElement cellsElement)
                    &&
                    cellsElement.ValueKind == JsonValueKind.Array)
                {
                    int fallbackIndex = 0;

                    foreach (JsonElement cell in cellsElement.EnumerateArray())
                    {
                        fallbackIndex++;

                        int columnIndex = fallbackIndex;

                        if (cell.TryGetProperty(
                                "column_index_right_to_left",
                                out JsonElement indexElement)
                            &&
                            indexElement.TryGetInt32(out int parsedIndex)
                            &&
                            parsedIndex > 0)
                        {
                            columnIndex = parsedIndex;
                        }

                        cells[columnIndex] =
                            GetString(cell, "text");

                        maxColumns = Math.Max(
                            maxColumns,
                            columnIndex
                        );

                        if (cell.TryGetProperty(
                                "review_required",
                                out JsonElement reviewElement)
                            &&
                            reviewElement.ValueKind == JsonValueKind.True)
                        {
                            review = true;
                        }
                    }
                }

                parsedRows.Add((
                    tableNo,
                    rowType,
                    cells,
                    review
                ));
            }
        }

        var result = new DataTable("InvoiceTable");

        result.Columns.Add("شماره جدول", typeof(string));

        result.Columns.Add("نوع ردیف", typeof(string));

        for (int i = 1; i <= maxColumns; i++)
        {
            result.Columns.Add(
                $"ستون {ToPersianDigits(i)}",
                typeof(string)
            );
        }

        result.Columns.Add("وضعیت بازبینی", typeof(string));

        foreach (var parsed in parsedRows)
        {
            DataRow dataRow = result.NewRow();

            dataRow["شماره جدول"] =
                ToPersianDigits(parsed.TableNo);

            dataRow["نوع ردیف"] =
                TranslateRowType(parsed.RowType);

            foreach (var cell in parsed.Cells)
            {
                string columnName =
                    $"ستون {ToPersianDigits(cell.Key)}";

                if (result.Columns.Contains(columnName))
                {
                    dataRow[columnName] = cell.Value;
                }
            }

            dataRow["وضعیت بازبینی"] =
                parsed.Review
                    ? "نیازمند بازبینی"
                    : "بازبینی اولیه نشده";

            result.Rows.Add(dataRow);
        }

        return result;
    }

    // =============================================
    // Export combined Excel
    // =============================================

    private async void ExportExcel_Click(
        object sender,
        RoutedEventArgs e)
    {
        if (!_hasRecognizedResult)
        {
            StatusText.Text =
                "ابتدا تصویر را استخراج کنید.";

            return;
        }

        // Commit edited cells
TableGrid.CommitEdit(System.Windows.Controls.DataGridEditingUnit.Cell, true);
TableGrid.CommitEdit(System.Windows.Controls.DataGridEditingUnit.Row, true);

        var dialog = new SaveFileDialog
        {
            Title = "ذخیره فایل اکسل",

            Filter = "Excel Workbook (*.xlsx)|*.xlsx",

            FileName = "MoboScanAI-Complete.xlsx",

            DefaultExt = ".xlsx",

            AddExtension = true
        };

        if (dialog.ShowDialog() != true)
            return;

        try
        {
            ExportExcelButton.IsEnabled = false;

            StatusText.Text =
                "در حال ساخت فایل Excel شامل متن و جدول...";

            // =====================================
            // Build document object
            // =====================================

            var document =
                new Dictionary<string, object?>();

            if (_documentResult.HasValue)
            {
                foreach (JsonProperty property
                         in _documentResult.Value.EnumerateObject())
                {
                    document[property.Name] =
                        property.Value.Clone();
                }
            }

            // Use edited text from WPF
            document["extracted_text"] =
                ExtractedTextBox.Text ?? "";

            // =====================================
            // Build raw table object
            // =====================================

            object tablePayload =
                _tableResult.HasValue
                    ? _tableResult.Value.Clone()
                    : new Dictionary<string, object>();

            // =====================================
            // Build editable headers and rows
            // =====================================

            string[] headers = Array.Empty<string>();

            var rows = new List<string[]>();

            if (_recognizedTable != null)
            {
                headers = _recognizedTable.Columns
                    .Cast<DataColumn>()
                    .Select(column => column.ColumnName)
                    .ToArray();

                foreach (DataRow dataRow in _recognizedTable.Rows)
                {
                    var values =
                        new string[_recognizedTable.Columns.Count];

                    for (int i = 0;
                         i < _recognizedTable.Columns.Count;
                         i++)
                    {
                        values[i] =
                            dataRow[i]?.ToString() ?? "";
                    }

                    rows.Add(values);
                }
            }

            // =====================================
            // Combined API payload
            // =====================================

            var payload = new
            {
                file_name = Path.GetFileName(
                    _selectedPath ?? "invoice"
                ),

                document,

                table = tablePayload,

                headers,

                rows
            };

            // =====================================
            // Send to FastAPI
            // =====================================

            using var response =
                await Http.PostAsJsonAsync(
                    "api/export-combined",
                    payload
                );

            await EnsureSuccessAsync(response);

            byte[] excelBytes =
                await response.Content.ReadAsByteArrayAsync();

            await File.WriteAllBytesAsync(
                dialog.FileName,
                excelBytes
            );

            StatusText.Text =
                "فایل Excel با موفقیت ذخیره شد: " +
                dialog.FileName;

            MessageBox.Show(
                "فایل Excel با موفقیت ساخته شد.\n\n" +
                "شیت اول: متن و اطلاعات سند\n" +
                "شیت دوم: جدول اقلام\n\n" +
                dialog.FileName,
                "خروجی Excel",
                MessageBoxButton.OK,
                MessageBoxImage.Information
            );
        }
        catch (Exception ex)
        {
            StatusText.Text =
                "خطا در ساخت Excel: " + ex.Message;

            MessageBox.Show(
                ex.Message,
                "خطای خروجی Excel",
                MessageBoxButton.OK,
                MessageBoxImage.Error
            );
        }
        finally
        {
            ExportExcelButton.IsEnabled =
                _hasRecognizedResult;
        }
    }

    // =============================================
    // Validation
    // =============================================

    private bool EnsureImageSelected()
    {
        if (!string.IsNullOrWhiteSpace(_selectedPath)
            &&
            File.Exists(_selectedPath))
        {
            return true;
        }

        StatusText.Text =
            "ابتدا تصویر فاکتور را انتخاب کنید.";

        MessageBox.Show(
            "ابتدا تصویر فاکتور را انتخاب کنید.",
            "MoboScanAI",
            MessageBoxButton.OK,
            MessageBoxImage.Warning
        );

        return false;
    }

    // =============================================
    // Multipart image
    // =============================================

    private static MultipartFormDataContent CreateImageForm(
        string path)
    {
        var form = new MultipartFormDataContent();

        var fileStream = File.OpenRead(path);

        var fileContent = new StreamContent(fileStream);

        string ext =
            Path.GetExtension(path).ToLowerInvariant();

        string contentType = ext switch
        {
            ".png" => "image/png",

            ".bmp" => "image/bmp",

            ".tif" or ".tiff" => "image/tiff",

            _ => "image/jpeg"
        };

        fileContent.Headers.ContentType =
            new MediaTypeHeaderValue(contentType);

        form.Add(
            fileContent,
            "file",
            Path.GetFileName(path)
        );

        return form;
    }

    // =============================================
    // HTTP error handling
    // =============================================

    private static async Task EnsureSuccessAsync(
        HttpResponseMessage response)
    {
        if (response.IsSuccessStatusCode)
            return;

        string body =
            await response.Content.ReadAsStringAsync();

        throw new InvalidOperationException(
            $"پاسخ سرور {(int)response.StatusCode}: {body}"
        );
    }

    // =============================================
    // JSON helpers
    // =============================================

    private static string GetString(
        JsonElement element,
        string propertyName)
    {
        if (!element.TryGetProperty(
                propertyName,
                out JsonElement value))
        {
            return "";
        }

        return value.ValueKind switch
        {
            JsonValueKind.String =>
                value.GetString() ?? "",

            JsonValueKind.Number =>
                value.ToString(),

            JsonValueKind.True =>
                "true",

            JsonValueKind.False =>
                "false",

            JsonValueKind.Null =>
                "",

            _ =>
                value.ToString()
        };
    }

    private static string Fallback(
        string value,
        string fallback)
    {
        return string.IsNullOrWhiteSpace(value)
            ? fallback
            : value;
    }

    // =============================================
    // Row type translation
    // =============================================

    private static string TranslateRowType(string value)
    {
        return value switch
        {
            "header" => "سرستون",

            "item" => "کالا / خدمات",

            "summary" => "جمع‌بندی / مالی",

            "empty" => "خالی",

            _ => value
        };
    }

    // =============================================
    // Persian digits
    // =============================================

    private static string ToPersianDigits(int number)
    {
        const string persian = "۰۱۲۳۴۵۶۷۸۹";

        return number
            .ToString()
            .Select(ch =>
                ch >= '0' && ch <= '9'
                    ? persian[ch - '0']
                    : ch
            )
            .Aggregate(
                "",
                (current, ch) => current + ch
            );
    }

    // =============================================
    // Load image
    // =============================================

    private static BitmapImage LoadBitmap(string path)
    {
        var bitmap = new BitmapImage();

        bitmap.BeginInit();

        bitmap.CacheOption =
            BitmapCacheOption.OnLoad;

        bitmap.UriSource =
            new Uri(path);

        bitmap.EndInit();

        bitmap.Freeze();

        return bitmap;
    }
}
