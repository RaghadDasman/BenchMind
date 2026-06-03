import 'package:flutter/material.dart';

void main() => runApp(const BenchMindApp());

class BenchMindApp extends StatelessWidget {
  const BenchMindApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: ThemeData(useMaterial3: true, colorSchemeSeed: Colors.indigo),
      home: const MainDashboard(),
    );
  }
}

class MainDashboard extends StatefulWidget {
  const MainDashboard({super.key});

  @override
  State<MainDashboard> createState() => _MainDashboardState();
}

class _MainDashboardState extends State<MainDashboard> {
  int _selectedIndex = 0;

  // هذه هي القائمة التي كانت تسبب الخطأ، تأكد أن الأسماء تطابق الكلاسات بالأسفل
  final List<Widget> _screens = [
    const UploadScreen(title: "Upload Dataset", icon: Icons.storage),
    const UploadScreen(title: "Upload RAG Docs", icon: Icons.description),
    const ModelSelectionScreen(),
    const ResultsDashboard(),
    const BenchmarkTableScreen(),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Row(
        children: [
          NavigationRail(
            extended: true,
            selectedIndex: _selectedIndex,
            onDestinationSelected: (i) => setState(() => _selectedIndex = i),
            destinations: const [
              NavigationRailDestination(
                icon: Icon(Icons.upload_file),
                label: Text('Datasets'),
              ),
              NavigationRailDestination(
                icon: Icon(Icons.library_books),
                label: Text('RAG Docs'),
              ),
              NavigationRailDestination(
                icon: Icon(Icons.settings),
                label: Text('Model Selection'),
              ),
              NavigationRailDestination(
                icon: Icon(Icons.dashboard),
                label: Text('Dashboard'),
              ),
              NavigationRailDestination(
                icon: Icon(Icons.table_chart),
                label: Text('Benchmarks'),
              ),
            ],
          ),
          const VerticalDivider(thickness: 1, width: 1),
          Expanded(child: _screens[_selectedIndex]),
        ],
      ),
    );
  }
}

// --- تأكد من وجود هذا الكلاس خارج الكلاسات الأخرى ---
class UploadScreen extends StatelessWidget {
  final String title;
  final IconData icon;

  const UploadScreen({super.key, required this.title, required this.icon});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(32.0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: Theme.of(context).textTheme.headlineMedium),
          const SizedBox(height: 20),
          Container(
            height: 300,
            width: double.infinity,
            decoration: BoxDecoration(
              border: Border.all(color: Colors.grey.shade300, width: 2),
              borderRadius: BorderRadius.circular(12),
              color: Colors.grey.shade50,
            ),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(icon, size: 64, color: Colors.indigo),
                const Text("Drag and drop files here or click to browse"),
                const SizedBox(height: 16),
                ElevatedButton(
                  onPressed: () {},
                  child: const Text("Select Files"),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class ModelSelectionScreen extends StatelessWidget {
  const ModelSelectionScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(32.0),
      child: Column(
        children: [
          DropdownButtonFormField<String>(
            decoration: const InputDecoration(labelText: "Select Model"),
            items: [
              "GPT-4o",
              "Claude 3.5 Sonnet",
              "Gemini 1.5 Pro",
            ].map((m) => DropdownMenuItem(value: m, child: Text(m))).toList(),
            onChanged: (val) {},
          ),
          const Spacer(),
          SizedBox(
            width: double.infinity,
            height: 60,
            child: ElevatedButton.icon(
              style: ElevatedButton.styleFrom(
                backgroundColor: Colors.indigo,
                foregroundColor: Colors.white,
              ),
              onPressed: () {},
              icon: const Icon(Icons.play_arrow),
              label: const Text(
                "RUN EVALUATION",
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class ResultsDashboard extends StatelessWidget {
  const ResultsDashboard({super.key});

  @override
  Widget build(BuildContext context) {
    return GridView.count(
      padding: const EdgeInsets.all(24),
      crossAxisCount: 3,
      children: [
        _metricCard("Faithfulness", "0.89", Colors.green),
        _metricCard("Answer Relevance", "0.92", Colors.blue),
        _metricCard("Context Precision", "0.78", Colors.orange),
      ],
    );
  }

  Widget _metricCard(String label, String val, Color color) {
    return Card(
      child: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(label, style: const TextStyle(fontSize: 16)),
            Text(
              val,
              style: TextStyle(
                fontSize: 48,
                fontWeight: FontWeight.bold,
                color: color,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class BenchmarkTableScreen extends StatelessWidget {
  const BenchmarkTableScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text("Model Benchmarks"),
        actions: [
          TextButton.icon(
            onPressed: () {},
            icon: const Icon(Icons.download),
            label: const Text("Export Report"),
          ),
        ],
      ),
      body: SingleChildScrollView(
        child: DataTable(
          columns: const [
            DataColumn(label: Text('Model')),
            DataColumn(label: Text('Latency (s)')),
            DataColumn(label: Text('Accuracy Score')),
          ],
          rows: const [
            DataRow(
              cells: [
                DataCell(Text('GPT-4o')),
                DataCell(Text('1.2')),
                DataCell(Text('94%')),
              ],
            ),
            DataRow(
              cells: [
                DataCell(Text('Claude 3.5')),
                DataCell(Text('0.9')),
                DataCell(Text('96%')),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
