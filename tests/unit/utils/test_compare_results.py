import pytest

from ssg.constants import SSG_REF_URIS
from utils import compare_results

BENCHMARK = """<Benchmark xmlns="http://checklists.nist.gov/xccdf/1.2"
    xmlns:dc="http://purl.org/dc/elements/1.1/">
<metadata><dc:creator>{creator}</dc:creator></metadata>
<Group><Rule id="{rule_id}">{stig}</Rule></Group>
<TestResult><rule-result idref="{rule_id}"><result>pass</result></rule-result></TestResult>
</Benchmark>"""


# ARF files nest the Benchmark below the root element, XCCDF result files do not
@pytest.fixture(params=["{0}", "<arf>{0}</arf>"], ids=["xccdf", "arf"])
def result_files(request, tmp_path):
    ssg = tmp_path / "ssg.xml"
    ssg.write_text(request.param.format(BENCHMARK.format(
        creator="SSG", rule_id="xccdf_org.ssgproject.content_rule_a",
        stig='<reference href="{0}">RHEL-09-000001</reference>'.format(
            SSG_REF_URIS["stigid"].replace("&", "&amp;")))))
    disa = tmp_path / "disa.xml"
    disa.write_text(request.param.format(BENCHMARK.format(
        creator="DISA", rule_id="xccdf_mil.disa.stig_rule_SV-1r1_rule",
        stig="<version>RHEL-09-000001</version>")))
    return str(ssg), str(disa)


@pytest.mark.parametrize("reverse", [False, True])
def test_compare_ssg_with_disa(result_files, reverse, monkeypatch, capsys):
    files = result_files[::-1] if reverse else result_files
    monkeypatch.setattr("sys.argv", ["compare_results.py", *files])

    with pytest.raises(SystemExit) as exit_info:
        compare_results.main()

    assert exit_info.value.code == 0
    assert "Same Status: 1" in capsys.readouterr().out
