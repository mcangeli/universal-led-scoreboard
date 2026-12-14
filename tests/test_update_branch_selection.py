"""Software update page should discover the installed branch without manual search."""
import subprocess
import unittest

from universal_led.configurator import HTML


class UpdateBranchSelectionTests(unittest.TestCase):
    def test_opening_system_page_automatically_checks_git(self):
        self.assertIn("if(name==='system'){refreshSystem();checkSoftwareUpdate();", HTML)

    def test_server_branch_is_default_after_page_refresh(self):
        self.assertIn("const selected=updateBranchUserSelected?picker.value:data.branch;", HTML)
        self.assertIn("let updateBranchUserSelected=false;", HTML)
        self.assertIn("updateBranchData=data;renderUpdateBranches();", HTML)

    def test_explicit_selection_survives_in_page_recheck(self):
        self.assertIn("function updateBranchChanged(){\n updateBranchUserSelected=true;", HTML)
        self.assertIn("picker.value=visible.includes(selected)?selected:", HTML)

    def run_branch_script(self, scenario):
        script = HTML.split("let updateAvailable=false;", 1)[1].split("async function copyUpdateLog()", 1)[0]
        harness = """
const assert=require('node:assert/strict');
const elements={};
const document={
 getElementById(id){
  if(!elements[id])elements[id]={value:'',checked:false,disabled:true,textContent:'',options:[],
   replaceChildren(){this.options=[];this.value=''},
   appendChild(option){this.options.push(option)}
  };
  return elements[id];
 },
 createElement(){return {value:'',textContent:''}}
};
const data={branch:'main',installed_version:'0.10.0',installed:'aaaaaaaa',remote:'aaaaaaaa',update_available:false,
 branches:['feature/0.9.10-news','main','feature/0.11.0-onboarding-health','feature/0.10.0-motorsport','feature/0.9.9-recovery','release/v0.9.0-rc.2','maintenance/0.9.x-docs','feature/plugin-settings','master']};
const picker=document.getElementById('update-branch');
const advanced=document.getElementById('update-show-all');
const button=document.getElementById('install-update');
const status=document.getElementById('update-status');
"""
        result = subprocess.run(
            ["node", "-"], input=harness+"\nlet updateAvailable=false;"+script+"\n"+scenario,
            text=True, capture_output=True, timeout=15, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_default_choices_stable_and_latest_development(self):
        self.run_branch_script("""
assert.deepEqual(updateBranchChoices(data,false).visible,['main','feature/0.11.0-onboarding-health']);
data.branch='feature/0.9.9-recovery';
assert.deepEqual(updateBranchChoices(data,false).visible,['main',data.branch,'feature/0.11.0-onboarding-health']);
data.branch='feature/plugin-settings';
assert.deepEqual(updateBranchChoices(data,false).visible,['main',data.branch,'feature/0.11.0-onboarding-health']);
""")

    def test_semantic_versions_and_release_candidates(self):
        self.run_branch_script("""
data.branches.push('feature/0.11.10-next','feature/0.11.9-before','release/v0.11.10-rc.2');
assert.deepEqual(updateBranchChoices(data,false).visible,['main','feature/0.11.10-next','release/v0.11.10-rc.2']);
data.installed_version='0.11.10';
assert.deepEqual(updateBranchChoices(data,false).visible,['main']);
data.branch='master';data.branches=['master','feature/0.9.9-old'];
assert.deepEqual(updateBranchChoices(data,false).visible,['master']);
""")

    def test_advanced_list_preserves_every_remote_branch(self):
        self.run_branch_script("""
updateBranchData=data;renderUpdateBranches();
assert.equal(picker.value,'main');assert.equal(button.disabled,true);
assert.match(picker.options[0].textContent,/Stable.*Installed/);
assert.match(picker.options[1].textContent,/Development/);
advanced.checked=true;renderUpdateBranches();
assert.deepEqual(picker.options.map(o=>o.value).sort(),[...data.branches].sort());
picker.value='feature/0.9.9-recovery';updateBranchChanged();
assert.equal(button.disabled,false);assert.match(status.textContent,/Selected branch: feature/);
renderUpdateBranches();assert.equal(picker.value,'feature/0.9.9-recovery');
advanced.checked=false;renderUpdateBranches();
assert.equal(picker.value,'main');assert.equal(button.disabled,true);
assert.equal(updateBranchUserSelected,false);
""")

    def test_installed_branch_selected_and_new_target_status_is_accurate(self):
        self.run_branch_script("""
data.branch='feature/0.11.0-onboarding-health';data.update_available=true;data.remote='bbbbbbbb';
updateBranchData=data;renderUpdateBranches();
assert.equal(picker.value,data.branch);assert.equal(button.disabled,false);
assert.match(status.textContent,/Remote: bbbbbbbb.*Update available/);
picker.value='main';updateBranchChanged();
assert.match(status.textContent,/Selected branch: main/);
assert.doesNotMatch(status.textContent,/bbbbbbbb/);
renderUpdateBranches();assert.equal(picker.value,'main');
updateRunning=true;renderUpdateBranches();assert.equal(button.disabled,true);
updateRunning=false;updateChecking=true;renderUpdateBranches();assert.equal(button.disabled,true);
""")

    def test_stale_or_unavailable_selection_cannot_be_submitted(self):
        self.run_branch_script("""
updateBranchData=data;renderUpdateBranches();picker.value='not-a-remote-branch';updateBranchChanged();
assert.equal(button.disabled,true);
""")


if __name__ == "__main__":
    unittest.main()
